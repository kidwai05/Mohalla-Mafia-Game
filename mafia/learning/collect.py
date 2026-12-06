"""collect

Turns the human-played games stored by the web server into the same dataset layout
as the self-play one (data/selfplay.npz), so the existing training code can read it.

    python -m mafia.learning.collect --db $DATABASE_URL --out data/human.npz
    python -m mafia.learning.collect --db sqlite:///data/games.sqlite --seats human

Rows come from the stored public event log (never by replaying the game with today's
code, which would diverge if an agent changed after the game was played) and go through
the same DatasetLogger as the simulated games: identical features, label and
neutral-observer posterior. Only finished games whose player consented are read.

--seats human   only the human's own rows: genuinely human behaviour (about 2-4 rows a game)
--seats all     every seat of the human-played games: 8 of 9 seats are AI behaviour,
                but the table is one a human sat at (about 9x more rows)
"""
from __future__ import annotations

import argparse
from types import SimpleNamespace

import numpy as np

from ..core.events import Event
from .features import COLUMNS, DatasetLogger

HUMAN_PATH = "data/human.npz"


def events_from_json(rows) -> list[Event]:
    return [Event(**{**e, "accused": tuple(e.get("accused", ()))}) for e in rows]


def rows_for_game(g: dict) -> np.ndarray:
    """Player-day rows for one stored game (g is one SqlStore.finished_games() entry)."""
    log = events_from_json(g["event_log"])
    roles = g["roles"]
    logger = DatasetLogger(g["seed"])
    cfg = SimpleNamespace(n_mafia=g["meta"]["n_mafia"])
    for m in g["day_marks"]:
        view = SimpleNamespace(log=log[:m["log_len"]], n=len(roles), alive=m["alive"],
                               day=m["day"], roles=roles, config=cfg)
        logger(view, None)
    return logger.array()


def build_dataset(games: list[dict], seats: str = "human", only_n: int | None = None):
    parts, pids = [], []
    kept = 0
    for g in games:
        if only_n is not None and len(g["roles"]) != only_n:
            continue
        A = rows_for_game(g)
        if seats == "human":
            A = A[A[:, COLUMNS.index("player")] == g["human_seat"]]
        if not len(A):
            continue
        kept += 1
        parts.append(A)
        pid = int((g["player_hash"] or "0")[:8], 16)
        pids.append(np.full(len(A), pid))
    X = np.vstack(parts) if parts else np.zeros((0, len(COLUMNS)))
    return X, (np.concatenate(pids) if pids else np.zeros(0, int)), kept


def collect(db: str | None = None, out: str = HUMAN_PATH, seats: str = "human",
            only_n: int | None = None) -> dict:
    from ..ui.store import SqlStore
    games = SqlStore(db).finished_games()
    X, pid, kept = build_dataset(games, seats, only_n)
    import os
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    np.savez_compressed(out, X=X, columns=np.array(COLUMNS), pid=pid)
    return {"games_in_db": len(games), "games_used": kept, "rows": int(len(X)),
            "players": int(len(set(pid.tolist()))), "path": out}


def main() -> None:
    ap = argparse.ArgumentParser(description="export human-played games as a training dataset")
    ap.add_argument("--db", help="postgres:// URL or sqlite:///path (default: DATABASE_URL, else data/games.sqlite)")
    ap.add_argument("--out", default=HUMAN_PATH)
    ap.add_argument("--seats", choices=["human", "all"], default="human")
    ap.add_argument("--only-n", type=int, help="keep only tables of this size (the self-play data is all 9 seats)")
    a = ap.parse_args()
    r = collect(a.db, a.out, a.seats, a.only_n)
    print(f"{r['games_used']} of {r['games_in_db']} finished consented games, "
          f"{r['players']} players, {r['rows']:,} rows -> {r['path']}")


if __name__ == "__main__":
    main()
