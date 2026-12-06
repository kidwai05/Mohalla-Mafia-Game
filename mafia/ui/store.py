"""Game stores: where a running game lives between two HTTP requests.

On a serverless host (Vercel) two requests of one game can hit two different
processes, so a game cannot live in a Python dict. Instead we persist only

    seed + config + the ordered list of human actions

and rebuild the live GameSession from that on every request (GameSession.restore).
Agents are seeded from the game seed, so the rebuilt game is identical; a replay
takes a few hundredths of a second.

Three stores share one interface:

    create(session)            first save, right after the game starts
    load(game_id)              -> (session, version)   KeyError if unknown
    save(session, version)     persist new actions; Conflict if another request
                               moved the game on in the meantime
    finish(session)            game over: keep the result for training (only if the
                               player consented)

    MemoryStore   default for `python main.py serve`: the old behaviour, nothing persisted
    SqlStore      sqlite (a file, for local collection/tests) or Postgres (Neon on Vercel)

make_store() picks one from DATABASE_URL.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from typing import Iterator, Optional

from .session import GameSession


class Conflict(Exception):
    """Another request changed this game after we loaded it."""


# ------------------------------------------------------------------- memory
class MemoryStore:
    def __init__(self, max_sessions: int = 200) -> None:
        self.max = max_sessions
        self._s: "OrderedDict[str, GameSession]" = OrderedDict()
        self._lock = threading.Lock()

    def create(self, s: GameSession) -> None:
        with self._lock:
            self._s[s.id] = s
            while len(self._s) > self.max:
                self._s.popitem(last=False)

    def load(self, gid: str):
        with self._lock:
            s = self._s.get(gid)
            if s is None:
                raise KeyError(gid)
            self._s.move_to_end(gid)
            s.touched = time.time()
            return s, 0

    def save(self, s: GameSession, version: int) -> None:
        pass                                   # the live object already has the action

    def finish(self, s: GameSession) -> None:
        pass


# ---------------------------------------------------------------------- sql
_DDL = (
    """CREATE TABLE IF NOT EXISTS games (
        game_id     TEXT PRIMARY KEY,
        seed        BIGINT NOT NULL,
        config      JSONB NOT NULL,
        actions     JSONB NOT NULL,
        version     INTEGER NOT NULL DEFAULT 0,
        status      TEXT NOT NULL DEFAULT 'active',
        consented   BOOLEAN NOT NULL DEFAULT FALSE,
        player_hash TEXT,
        created_at  DOUBLE PRECISION NOT NULL,
        updated_at  DOUBLE PRECISION NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS game_results (
        game_id     TEXT PRIMARY KEY REFERENCES games (game_id) ON DELETE CASCADE,
        roles       JSONB NOT NULL,
        brains      JSONB NOT NULL,
        human_seat  INTEGER,
        event_log   JSONB NOT NULL,
        day_marks   JSONB NOT NULL,
        meta        JSONB NOT NULL,
        winner      TEXT NOT NULL,
        days        INTEGER NOT NULL,
        timed_out   BOOLEAN NOT NULL,
        finished_at DOUBLE PRECISION NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS games_updated ON games (updated_at)",
)

DEFAULT_SQLITE = "data/games.sqlite"


def _json(v):
    """JSONB comes back as Python objects from Postgres and as text from sqlite."""
    return json.loads(v) if isinstance(v, (str, bytes)) else v


def hash_player(player: Optional[str]) -> Optional[str]:
    if not player:
        return None
    return hashlib.sha256(("mohalla:" + str(player)).encode()).hexdigest()[:16]


class SqlStore:
    def __init__(self, url: Optional[str] = None) -> None:
        url = url or os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
        self.pg = url.startswith(("postgres://", "postgresql://"))
        if self.pg:
            self.url = url
        else:
            self.url = url[len("sqlite:///"):] if url.startswith("sqlite:///") else (url or DEFAULT_SQLITE)
            if self.url != ":memory:":
                os.makedirs(os.path.dirname(self.url) or ".", exist_ok=True)
        self._ready = False
        self._lock = threading.Lock()
        self._shared = None                       # one connection for sqlite :memory:

    # ---- plumbing
    def _q(self, sql: str) -> str:
        if self.pg:
            return sql.replace("?", "%s").replace("{J}", "::jsonb")
        return sql.replace("{J}", "").replace("JSONB", "TEXT")

    @contextmanager
    def _cur(self) -> Iterator:
        if self.pg:
            import psycopg
            with psycopg.connect(self.url) as conn:        # commits on clean exit
                with conn.cursor() as cur:
                    yield cur
            return
        if self.url == ":memory:":
            with self._lock:
                if self._shared is None:
                    self._shared = sqlite3.connect(":memory:", check_same_thread=False)
                    self._shared.execute("PRAGMA foreign_keys = ON")
                cur = self._shared.cursor()
                try:
                    yield cur
                    self._shared.commit()
                except Exception:
                    self._shared.rollback()
                    raise
            return
        conn = sqlite3.connect(self.url, timeout=10)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            cur = conn.cursor()
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _schema(self) -> None:
        if self._ready:
            return
        with self._cur() as cur:
            for stmt in _DDL:
                cur.execute(self._q(stmt))
        self._ready = True

    def _run(self, sql: str, params: tuple = (), fetch: bool = False):
        self._schema()
        with self._cur() as cur:
            cur.execute(self._q(sql), params)
            if fetch:
                return cur.fetchall()
            return cur.rowcount

    # ---- store interface
    def create(self, s: GameSession) -> None:
        now = time.time()
        self._run(
            "INSERT INTO games (game_id, seed, config, actions, version, status, consented,"
            " player_hash, created_at, updated_at) VALUES (?, ?, ?{J}, ?{J}, 0, 'active', ?, ?, ?, ?)",
            (s.id, s.seed, json.dumps(s.cfg), json.dumps(s.actions), s.consent,
             hash_player(s.player), now, now))
        if s.over:
            self.finish(s)

    def load(self, gid: str):
        rows = self._run(
            "SELECT config, actions, version, consented, player_hash FROM games WHERE game_id = ?",
            (gid,), fetch=True)
        if not rows:
            raise KeyError(gid)
        cfg, actions, version, consented, player = rows[0]
        s = GameSession.restore(gid, _json(cfg), _json(actions), bool(consented), player)
        return s, int(version)

    def save(self, s: GameSession, version: int) -> None:
        n = self._run(
            "UPDATE games SET actions = ?{J}, version = version + 1, updated_at = ?"
            " WHERE game_id = ? AND version = ?",
            (json.dumps(s.actions), time.time(), s.id, version))
        if n != 1:
            raise Conflict("this game was changed by another request; try again")

    def finish(self, s: GameSession) -> None:
        self._run("UPDATE games SET status = 'finished', updated_at = ? WHERE game_id = ?",
                  (time.time(), s.id))
        if s.human is None or not s.consent:
            return                                # spectator games and non-consenting players: no result kept
        p = s.result_payload()
        self._run(
            "INSERT INTO game_results (game_id, roles, brains, human_seat, event_log, day_marks,"
            " meta, winner, days, timed_out, finished_at)"
            " VALUES (?, ?{J}, ?{J}, ?, ?{J}, ?{J}, ?{J}, ?, ?, ?, ?)"
            " ON CONFLICT (game_id) DO NOTHING",
            (s.id, json.dumps(p["roles"]), json.dumps(p["brains"]), p["human_seat"],
             json.dumps(p["event_log"]), json.dumps(p["day_marks"]), json.dumps(p["meta"]),
             p["winner"], p["days"], p["timed_out"], time.time()))

    # ---- export (used by mafia.learning.collect)
    def finished_games(self) -> list[dict]:
        rows = self._run(
            "SELECT g.game_id, g.seed, g.player_hash, r.roles, r.brains, r.human_seat,"
            " r.event_log, r.day_marks, r.meta, r.winner, r.days, r.timed_out"
            " FROM game_results r JOIN games g ON g.game_id = r.game_id"
            " WHERE g.consented = ? AND g.status = 'finished' ORDER BY r.finished_at",
            (True,), fetch=True)
        keys = ("game_id", "seed", "player_hash", "roles", "brains", "human_seat",
                "event_log", "day_marks", "meta", "winner", "days", "timed_out")
        out = []
        for row in rows:
            d = dict(zip(keys, row))
            for k in ("roles", "brains", "event_log", "day_marks", "meta"):
                d[k] = _json(d[k])
            out.append(d)
        return out

    def purge_unconsented(self, older_than_hours: float = 24.0) -> int:
        """Delete stored games whose player did not consent (they are kept only while playing)."""
        cutoff = time.time() - older_than_hours * 3600
        return self._run("DELETE FROM games WHERE consented = ? AND updated_at < ?",
                         (False, cutoff))


def make_store(require_db: bool = False, url: Optional[str] = None):
    """DATABASE_URL (or POSTGRES_URL, which Vercel's Neon integration sets) selects SqlStore;
    otherwise the in-memory store. On Vercel a database is mandatory."""
    url = url or os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if url:
        return SqlStore(url)
    if require_db:
        raise RuntimeError(
            "DATABASE_URL is not set. A serverless deployment cannot keep games in memory; "
            "add a Postgres database (e.g. Neon) in the Vercel dashboard.")
    return MemoryStore()
