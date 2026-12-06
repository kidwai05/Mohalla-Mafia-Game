"""GameSession: one browser game, and the rules for what the browser may see.

Owner: Fatema   Milestone: M5

The Director knows everything. This layer decides what leaves the server:
  * a normal player never receives another player's role, the secret night moves,
    or another character's beliefs, until they are dead or the game is over;
  * a spectator ("watch the AIs") sees everything from the start.
Every outgoing transcript item passes through serialize().
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict
from collections import OrderedDict
from typing import Any, Optional

from ..agents.reasoning import cap, facts, reasons_for
from ..belief.hypotheses import count_hypotheses
from ..core.config import (DETECTIVE, DOCTOR, MAFIA, ROLE_NAMES, VILLAGER,
                           GameConfig)
from ..core.events import (Event, GameOver, Message, NightActions, Phase,
                           ProbeResult, Speech, Vote, VoteResult)
from ..director import Director, Pending, Step
from ..roster import (CHARACTER_KEYS, CHARACTER_NAMES, MAX_PLAYERS, MIN_PLAYERS,
                      archetype_of, key_of, make_assign)

ROLE_BY_NAME = {"villager": VILLAGER, "mafia": MAFIA, "doctor": DOCTOR,
                "detective": DETECTIVE}


class Forbidden(Exception):
    pass


def _int(v, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{what} must be a whole number")
    return v


# the only client fields that can change the game; recorded so a game can be replayed
_ACTION_KEYS = ("kind", "target", "verdict", "text", "why", "counter")


class GameSession:
    def __init__(self, name: str = "Ali", human: bool = True,
                 reveal: bool = False, mode: str = "mixed",
                 seed: Optional[int] = None, role: Optional[str] = None,
                 chars: Optional[list] = None, me: Optional[str] = None,
                 game_id: Optional[str] = None, consent: bool = False,
                 player: Optional[str] = None) -> None:
        if role is not None and role not in ROLE_BY_NAME:
            raise ValueError(f"role must be one of {sorted(ROLE_BY_NAME)}")
        self.id = game_id or uuid.uuid4().hex[:16]
        self.seed = int(seed) if seed is not None else uuid.uuid4().int % (1 << 30)
        # Everything needed to rebuild this exact game: the config below plus the ordered
        # list of human actions. Agents are seeded from the game seed, so the same inputs
        # always give the same game (this is what lets the server be stateless).
        self.cfg = {"name": name, "human": bool(human), "reveal": bool(reveal),
                    "mode": mode, "seed": self.seed, "role": role,
                    "chars": None if chars is None else [str(c) for c in chars],
                    "me": me}
        self.actions: list[dict] = []        # human actions accepted so far, in order
        self.marks: list[dict] = []          # end-of-day snapshots (for the dataset)
        self.consent = bool(consent)
        self.player = player
        self.name = (name or "Ali").strip()[:9] or "Ali"
        self.reveal = bool(reveal)
        self.mode = mode
        self.lock = threading.Lock()
        self.touched = time.time()
        # The player chooses WHICH characters sit down (and which one they are). That is all
        # they choose: the brain and the role behind each character are dealt from the game
        # seed, new every game, exactly as before.
        self.chars = None
        names, n = None, 9
        if chars is not None:
            chars = [str(c) for c in chars]
            if not MIN_PLAYERS <= len(chars) <= MAX_PLAYERS:
                raise ValueError(f"choose between {MIN_PLAYERS} and {MAX_PLAYERS} characters")
            if len(set(chars)) != len(chars) or any(c not in CHARACTER_NAMES for c in chars):
                raise ValueError("unknown or repeated character")
            if human:
                me = me or chars[0]
                if me not in chars:
                    raise ValueError("your character must be one of the chosen characters")
                chars = [me] + [c for c in CHARACTER_KEYS if c in chars and c != me]   # you sit in seat 0
            else:
                chars = [c for c in CHARACTER_KEYS if c in chars]
            self.chars = chars
            names, n = [CHARACTER_NAMES[c] for c in chars], len(chars)
            self.name = names[0]
        assign, self.keys = make_assign(self.seed, human, mode, n)
        self.d = Director.create(
            self.seed, human=human, human_role=ROLE_BY_NAME.get(role),
            human_name=self.name, assign=assign, narrate=True,
            pause_phases=not human, names=names, day_hook=self._snap,
            config=GameConfig(n=n, reveal_roles=self.reveal))
        self.human = self.d.human            # seat 0, or None when spectating
        self._god = self.human is None       # may the client see every secret?
        self._started = False

    # --------------------------------------------------------- persistence
    def _snap(self, game, agents) -> None:
        """Director day_hook: remember how much of the log existed at the end of each
        day and who was alive, exactly what the dataset logger needs."""
        self.marks.append({"day": game.day, "log_len": len(game.log),
                           "alive": [bool(a) for a in game.alive]})

    @classmethod
    def restore(cls, game_id: str, cfg: dict, actions: list,
                consent: bool = False, player: Optional[str] = None) -> "GameSession":
        """Rebuild a game from its seed/config and its recorded human actions."""
        s = cls(**cfg, game_id=game_id, consent=consent, player=player)
        s.start()
        for a in actions:
            s.act(a)
        return s

    def result_payload(self) -> dict:
        """Everything a finished game contributes to the human dataset."""
        g, r = self.game, self.d.result
        brains = (["human"] if self.human is not None else []) + list(self.keys)
        return {"roles": [int(x) for x in g.roles], "brains": brains,
                "human_seat": self.human,
                "event_log": [asdict(e) for e in g.log],
                "day_marks": self.marks, "winner": r.winner, "days": int(r.days),
                "timed_out": bool(r.timed_out),
                "meta": {"n": g.n, "n_mafia": g.config.n_mafia,
                         "reveal_roles": self.reveal, "mode": self.mode}}

    # ------------------------------------------------------------- queries
    @property
    def game(self):
        return self.d.game

    @property
    def over(self) -> bool:
        return self.d.result is not None

    def god_now(self) -> bool:
        return self._god or self.over

    def setup(self) -> dict:
        g = self.game
        out: dict[str, Any] = {
            "game_id": self.id, "n": g.n, "names": list(g.names),
            "spectator": self.human is None, "reveal": self.reveal,
            "role_names": list(ROLE_NAMES), "chars": self.chars,
            "worlds": count_hypotheses(g.n, g.config.n_mafia),
            "n_mafia": g.config.n_mafia, "you": None, "roles": None,
        }
        if self.human is not None:
            o = self.d.observation()
            out["you"] = {"seat": 0, "role": o.role, "teammates": list(o.teammates)}
        if self._god:
            out["roles"] = list(g.roles)
            out["brains"] = [self._brain_card(s) for s in range(g.n)]   # a spectator may see who thinks how
        return out

    def _brain_card(self, seat: int) -> dict:
        ag = self.d.brain_of(seat)
        return {"archetype": "You" if ag is None else archetype_of(ag),
                "name": "You" if ag is None else ag.name,
                "technique": "" if ag is None else ag.technique}

    # ---------------------------------------------------------- serializing
    def _reveal_list(self) -> list[dict]:
        g, out = self.game, []
        for s in range(g.n):
            ag = self.d.brain_of(s)
            out.append({
                "seat": s, "name": g.names[s], "role": g.roles[s],
                "you": s == self.human,
                "brain": "You" if ag is None else ag.name,
                "archetype": "You" if ag is None else archetype_of(ag),
                "technique": "" if ag is None else ag.technique,
                "key": "human" if ag is None else key_of(ag)})
        return out

    def serialize(self, item) -> list[dict]:
        """One transcript item -> zero or more JSON items, secrets filtered."""
        g = self.game
        if isinstance(item, Phase):
            return [{"t": "phase", "phase": item.phase, "day": item.day}]
        if isinstance(item, Message):
            sp = item.speech
            return [{"t": "msg", "seat": item.seat, "round": item.round,
                     "kind": sp.kind, "to": sp.target if sp.target >= 0 else None,
                     "text": sp.text, "why": sp.why, "verdict": sp.verdict,
                     "counter": None if sp.counter is None else
                     {"to": sp.counter[0], "why": sp.counter[1]}}]
        if isinstance(item, Event):
            out = [{"t": "ev", "kind": item.kind, "day": item.day,
                    "actor": item.actor if item.actor >= 0 else None,
                    "target": item.target if item.target >= 0 else None,
                    "verdict": item.verdict, "reason": item.reason,
                    "accused": list(item.accused),
                    "role": item.role if item.role >= 0 else None,
                    "how": item.how}]
            if (item.kind == "death" and item.target == self.human
                    and not self._god):
                self._god = True                 # the human is out: lift the veil
                out.append({"t": "god", "roles": list(g.roles)})
            return out
        if isinstance(item, ProbeResult):
            return [{"t": "probe", "night": item.night, "target": item.target,
                     "mafia": item.mafia}]
        if isinstance(item, NightActions):
            # decided by position in the stream, never by the server's current state:
            # one response can span the human's death and the rest of the game
            if not self._god:
                return []
            mv = lambda m: None if m is None else {      # noqa: E731
                "seat": m.seat, "target": m.target, "why": m.why}
            return [{"t": "night", "day": item.day, "kill": mv(item.kill),
                     "protect": mv(item.protect), "probe": mv(item.probe)}]
        if isinstance(item, VoteResult):
            return [{"t": "tally", "eliminated": item.eliminated,
                     "counts": {str(k): v for k, v in item.counts.items()},
                     "tie": item.tie}]
        if isinstance(item, GameOver):
            self._god = True
            return [{"t": "god", "roles": list(g.roles)},
                    {"t": "over", "winner": item.winner, "day": item.day,
                     "timed_out": item.timed_out, "reveal": self._reveal_list()}]
        return []

    @staticmethod
    def _pending(p: Optional[Pending]) -> Optional[dict]:
        if p is None:
            return None
        return {"kind": p.kind, "seat": p.seat, "options": list(p.options),
                "round": p.round, "challenger": p.challenger,
                "challenge": p.challenge, "votes": [list(v) for v in p.votes],
                "can_abstain": p.can_abstain,
                "forbidden": p.forbidden if p.forbidden >= 0 else None,
                "hint": None if p.hint is None else
                {"seat": p.hint.seat, "target": p.hint.target, "why": p.hint.why},
                "quote": p.quote, "quote_why": p.quote_why, "verdict": p.verdict}

    def step_json(self, step: Step) -> dict:
        items: list[dict] = []
        for it in step.items:
            items.extend(self.serialize(it))
        return {"game_id": self.id, "items": items,
                "pending": self._pending(step.pending),
                "over": step.done, "winner": step.winner}

    # --------------------------------------------------------------- actions
    def start(self) -> dict:
        if self._started:
            raise ValueError("game already started")
        self._started = True
        return self.step_json(self.d.advance())

    def act(self, data: dict) -> dict:
        p = self.d._pending
        if p is None:
            raise ValueError("no action is expected right now")
        text = str(data.get("text", ""))[:300]
        why = str(data.get("why", ""))[:400]
        if p.kind == "continue":
            action: Any = None
        elif p.kind in ("night_kill", "night_protect", "night_probe"):
            action = _int(data.get("target"), "target")
        elif p.kind == "speak":
            kind = str(data.get("kind", ""))
            tgt = data.get("target", -1)
            action = Speech(kind, -1 if tgt is None else _int(tgt, "target"),
                            text, why, str(data.get("verdict", "")))
        elif p.kind == "reply":
            c = data.get("counter")
            counter = None if not c else (_int(c.get("to"), "counter.to"),
                                          str(c.get("why", ""))[:400])
            action = Speech("reply", p.challenger, text, why, counter=counter)
        elif p.kind == "vote":
            action = Vote(_int(data.get("target", -1), "target"), why)
        else:
            raise ValueError(f"unsupported request {p.kind}")
        out = self.step_json(self.d.submit(action))
        self.actions.append({k: data[k] for k in _ACTION_KEYS if k in data})
        return out

    # ---------------------------------------------------------------- minds
    def mind(self, viewer: int) -> dict:
        g = self.game
        if not (0 <= viewer < g.n):
            raise ValueError("no such seat")
        if not self.god_now() and viewer != self.human:
            raise Forbidden("other characters' beliefs are hidden until you are out")
        if viewer == self.human and not g.alive[viewer] and not self.over:
            pass                                  # a dead human may still look
        ag = self.d.brain_of(viewer)
        info = {"viewer": viewer, "brain": "You" if ag is None else ag.name,
                "technique": "" if ag is None else ag.technique,
                "archetype": "You" if ag is None else archetype_of(ag),
                "worlds": count_hypotheses(g.n, g.config.n_mafia)}
        m = self.d.mind(viewer)
        if m is None:
            return {**info, "available": False}
        B, obs = m
        rows = {}
        for j in range(g.n):
            if j == viewer:
                continue
            fs = [f for f in facts(obs, j, B) if abs(f.w) >= 0.7]
            rows[str(j)] = {"m": float(B.mafia[j]),
                            "line": cap(fs[0].text) + "." if fs
                            else "No hard evidence yet."}
        return {**info, "available": True, "players": rows}

    def reasons(self, to: int, kind: str) -> list[str]:
        if self.human is None:
            raise Forbidden("spectators do not speak")
        g = self.game
        if not (0 <= to < g.n):
            raise ValueError("no such seat")
        if kind not in ("accuse", "defend"):
            raise ValueError("kind must be accuse or defend")
        m = self.d.mind(self.human)
        B = None if m is None else m[0]
        return reasons_for(self.d.observation(), self.human, to, kind, B)


class SessionStore:
    def __init__(self, max_sessions: int = 200) -> None:
        self.max = max_sessions
        self._s: "OrderedDict[str, GameSession]" = OrderedDict()
        self._lock = threading.Lock()

    def add(self, s: GameSession) -> None:
        with self._lock:
            self._s[s.id] = s
            while len(self._s) > self.max:
                self._s.popitem(last=False)

    def get(self, gid: str) -> GameSession:
        with self._lock:
            s = self._s.get(gid)
            if s is None:
                raise KeyError(gid)
            self._s.move_to_end(gid)
            s.touched = time.time()
            return s
