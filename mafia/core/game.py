"""Game rules: seeded deal, night resolution, day vote, win check.

Owner: Fatema   Milestone: M1

Pure rules. No AI, no UI, no input. All randomness comes from
random.Random(seed), so a seed always produces the same deal.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional, Sequence

from .config import (DETECTIVE, DOCTOR, MAFIA, MAFIA_TEAM, NAMES, TOWN,
                     GameConfig)
from .events import (Event, NightResult, Observation, ProbeResult, Speech,
                     Vote, VoteResult)


@dataclass(frozen=True)
class GameResult:
    seed: int
    winner: str
    days: int
    timed_out: bool
    roles: tuple[int, ...]


class Game:
    def __init__(self, config: Optional[GameConfig] = None, seed: int = 0,
                 human_name: Optional[str] = None,
                 human_role: Optional[int] = None,
                 names: Optional[Sequence[str]] = None) -> None:
        self.config = config or GameConfig()
        fixed_names, names = names, None
        self.seed = seed
        self.rng = random.Random(seed)
        n = self.config.n

        roles = self.config.role_pool()
        self.rng.shuffle(roles)
        names = list(NAMES)
        self.rng.shuffle(names)
        names = names[:n]
        if fixed_names is not None:              # the player picked the characters (seat order)
            if len(fixed_names) != n or len(set(fixed_names)) != n:
                raise ValueError("need one distinct name per seat")
            names = list(fixed_names)            # (the shuffle above still ran, so the role/brain stream is unchanged)

        if human_role is not None:               # human sits in seat 0
            j = roles.index(human_role)
            roles[0], roles[j] = roles[j], roles[0]
        if human_name is not None:
            if human_name in names[1:]:          # avoid duplicate names
                names[names.index(human_name)] = names[0]
            names[0] = human_name

        self.roles: tuple[int, ...] = tuple(roles)
        self.names: tuple[str, ...] = tuple(names)
        self.alive: list[bool] = [True] * n
        self.day = 0
        self.phase = "setup"
        self.log: list[Event] = []
        self.probes: dict[int, list[ProbeResult]] = {}
        self.last_protect = -1

    # ------------------------------------------------------------- queries
    @property
    def n(self) -> int:
        return self.config.n

    def alive_ids(self) -> list[int]:
        return [i for i, a in enumerate(self.alive) if a]

    def seats_with(self, role: int) -> list[int]:
        return [i for i in self.alive_ids() if self.roles[i] == role]

    def winner(self) -> Optional[str]:
        alive = self.alive_ids()
        maf = sum(1 for i in alive if self.roles[i] == MAFIA)
        if maf == 0:
            return TOWN
        if maf >= len(alive) - maf:
            return MAFIA_TEAM
        return None

    def result(self) -> GameResult:
        w = self.winner()
        return GameResult(self.seed, w or MAFIA_TEAM, self.day,
                          w is None, self.roles)

    def observation(self, seat: int) -> Observation:
        role = self.roles[seat]
        return Observation(
            seat=seat, role=role, day=self.day, phase=self.phase,
            n_mafia=self.config.n_mafia, names=self.names,
            alive=tuple(self.alive), log=tuple(self.log),
            teammates=tuple(i for i in range(self.n)
                            if role == MAFIA and i != seat
                            and self.roles[i] == MAFIA),
            probes=tuple(self.probes.get(seat, ())),
            last_protect=self.last_protect if role == DOCTOR else -1)

    # --------------------------------------------------------------- night
    def start_night(self) -> None:
        self.day += 1
        self.phase = "night"

    def resolve_night(self, kill: int, protect: int = -1,
                      probe: int = -1) -> NightResult:
        if self.phase != "night":
            raise ValueError("not night")
        if not (0 <= kill < self.n) or not self.alive[kill] \
                or self.roles[kill] == MAFIA:
            raise ValueError(f"illegal kill target {kill}")
        if protect != -1 and (not (0 <= protect < self.n)
                              or not self.alive[protect]
                              or protect == self.last_protect):
            raise ValueError(f"illegal protect target {protect}")

        probe_result = None
        det = next(iter(self.seats_with(DETECTIVE)), None)
        if det is not None and probe != -1:
            if not (0 <= probe < self.n) or not self.alive[probe] or probe == det:
                raise ValueError(f"illegal probe target {probe}")
            probe_result = ProbeResult(self.day, probe,
                                       self.roles[probe] == MAFIA)
            self.probes.setdefault(det, []).append(probe_result)

        self.last_protect = protect
        self.phase = "day"
        if kill == protect:
            self.log.append(Event("save", self.day))
            return NightResult(None, True, probe_result)

        accused = tuple(e.target for e in self.log
                        if e.kind == "accuse" and e.actor == kill)
        self.log.append(Event("night", self.day, target=kill, accused=accused))
        self._kill(kill, "night")
        return NightResult(kill, False, probe_result)

    def _kill(self, seat: int, how: str) -> None:
        shown = self.roles[seat] if self.config.reveal_roles else -1
        self.log.append(Event("death", self.day, target=seat, role=shown,
                              how=how))
        self.alive[seat] = False

    # ----------------------------------------------------------------- day
    def apply_speech(self, seat: int, sp: Speech) -> None:
        if not self.alive[seat]:
            raise ValueError("dead players cannot speak")
        d = self.day
        if sp.kind == "accuse":
            self._check_target(seat, sp.target, allow_self=False)
            self.log.append(Event("accuse", d, seat, sp.target, reason=sp.why))
        elif sp.kind == "defend":
            self._check_target(seat, sp.target, allow_self=True)
            self.log.append(Event("defend", d, seat, sp.target))
        elif sp.kind == "claim":
            self._check_target(seat, sp.target, allow_self=False)
            if sp.verdict not in ("mafia", "innocent"):
                raise ValueError("claim needs verdict 'mafia' or 'innocent'")
            self.log.append(Event("claim", d, seat, sp.target,
                                  verdict=sp.verdict))
        elif sp.kind == "pass":
            self.log.append(Event("pass", d, seat))
        elif sp.kind == "reply":
            if sp.counter is not None:
                to, why = sp.counter
                self._check_target(seat, to, allow_self=False)
                self.log.append(Event("accuse", d, seat, to, reason=why))
        elif sp.kind == "stand":
            pass    # repeating an earlier accusation: spoken, not new evidence
        else:
            raise ValueError(f"unknown speech kind {sp.kind!r}")

    def apply_vote(self, seat: int, v: Vote) -> None:
        if not self.alive[seat]:
            raise ValueError("dead players cannot vote")
        if v.target < 0:
            return                                   # abstain
        self._check_target(seat, v.target, allow_self=False)
        self.log.append(Event("vote", self.day, seat, v.target, reason=v.why))

    def tally(self, votes: Sequence[tuple[int, int]]) -> VoteResult:
        counts: dict[int, int] = {}
        for _, to in votes:
            if to >= 0:
                counts[to] = counts.get(to, 0) + 1
        top = max(counts.values(), default=0)
        leaders = [k for k, c in counts.items() if c == top]
        if top == 0 or len(leaders) != 1:
            return VoteResult(None, counts, len(leaders) > 1)
        who = leaders[0]
        self._kill(who, "vote")
        return VoteResult(who, counts, False)

    def _check_target(self, seat: int, target: int, allow_self: bool) -> None:
        if not (0 <= target < self.n) or not self.alive[target]:
            raise ValueError(f"target {target} is not a living player")
        if target == seat and not allow_self:
            raise ValueError("cannot target yourself")
