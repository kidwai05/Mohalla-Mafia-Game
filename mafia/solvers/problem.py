"""WorldProblem: "find the most likely role assignment" as a search problem.

Owner: Fatema   Milestone: M2

Every piece of public evidence involves at most two seats, so the log-likelihood
of a world decomposes exactly into
        score(world) = sum_i unary[i][role_i] + sum_{i<j} pair[i][j][role_i][role_j]
Hard facts (own role, Mafia partner, Detective probes, revealed roles) restrict
each seat's allowed roles (a 4-bit mask). Role counts must match the deal.

The tables are built by calling the SAME log_likelihood() the BeliefModel uses,
so the two can never drift apart (tests check them against each other). Scores
are scaled to integers so that ties are exact and every solver can be required
to return the identical world.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from ..belief.likelihood import EVIDENCE_KINDS, log_likelihood
from ..core.config import MAFIA
from ..core.events import Event, Observation
from ..core.params import AgentParams

SCALE = 10 ** 9
FULL = 0b1111                       # every role allowed
_RA = np.repeat(np.arange(4), 4)    # all 16 (role_a, role_b) combinations
_RB = np.tile(np.arange(4), 4)


def default_mafia(n: int) -> int:
    """Mafia count used for tables of other sizes (9 -> 2, 15 -> 4)."""
    return max(1, round(n * 0.25))


class WorldProblem:
    def __init__(self, n: int, counts: tuple, domains: tuple,
                 unary: np.ndarray, pair: np.ndarray) -> None:
        self.n = n
        self.counts = tuple(counts)          # seats per role: V, Mafia, Doctor, Detective
        self.domains = tuple(domains)        # allowed-role bitmask per seat
        self.unary = unary                   # (n, 4) int64
        self.pair = pair                     # (n, n, 4, 4) int64, only i<j used
        self.U = unary.tolist()
        self.P = pair.tolist()
        self._bounds = None

    # ------------------------------------------------------------ building
    @classmethod
    def from_observation(cls, obs: Observation,
                         params: Optional[AgentParams] = None) -> "WorldProblem":
        params = params or AgentParams()
        n, m = obs.n, obs.n_mafia
        counts = (n - m - 2, m, 1, 1)
        dom = [FULL] * n
        dom[obs.seat] = 1 << obs.role
        for t in obs.teammates:
            dom[t] = 1 << MAFIA
        for r in obs.probes:
            dom[r.target] &= (1 << MAFIA) if r.mafia else (FULL & ~(1 << MAFIA))
        for e in obs.log:
            if e.kind == "death" and e.role >= 0:
                dom[e.target] &= 1 << e.role

        F = np.zeros((n, n, 4, 4))
        U = np.zeros((n, 4))
        for e in obs.log:
            if e.kind not in EVIDENCE_KINDS or e.actor == obs.seat:
                continue                     # my own acts are not evidence
            if e.kind == "night":
                for b in e.accused:          # one unary term per accused seat
                    w = np.zeros((4, n), dtype=np.uint8)
                    w[:, b] = np.arange(4)
                    U[b] += log_likelihood(Event("night", e.day, accused=(b,)),
                                           w, params)
                continue
            a, t = e.actor, e.target
            w = np.zeros((16, n), dtype=np.uint8)
            if a == t:                       # e.g. defending yourself
                w[:, a] = _RA
                U[a] += log_likelihood(e, w, params)[_RA == _RB]
            else:
                w[:, a], w[:, t] = _RA, _RB
                ll = log_likelihood(e, w, params).reshape(4, 4)
                if a < t:
                    F[a, t] += ll
                else:
                    F[t, a] += ll.T
        return cls(n, counts, tuple(dom),
                   np.rint(U * SCALE).astype(np.int64),
                   np.rint(F * SCALE).astype(np.int64))

    # ------------------------------------------------------------- scoring
    def score(self, world) -> int:
        s = 0
        for i in range(self.n):
            s += self.U[i][world[i]]
            row = self.P[i]
            for j in range(i + 1, self.n):
                s += row[j][world[i]][world[j]]
        return s

    def log_score(self, world) -> float:
        return self.score(world) / SCALE

    def is_consistent(self, world) -> bool:
        if any(not (self.domains[i] >> r) & 1 for i, r in enumerate(world)):
            return False
        return all(world.count(r) == c for r, c in enumerate(self.counts))

    # --------------------------------------------- optimistic bounds (A*)
    def bounds(self):
        """UB[k][mask]: best unary term over roles in mask.
        PB[i][j][ri][mask]: best pair term given seat i's role, seat j in mask.
        PB2[i][j][mi][mj]: best pair term with both seats free in their masks."""
        if self._bounds is None:
            n = self.n
            bits = [[r for r in range(4) if (m >> r) & 1] for m in range(16)]
            UB = [[max((self.U[k][r] for r in bits[m]), default=0)
                   for m in range(16)] for k in range(n)]
            PB = [[None] * n for _ in range(n)]
            PB2 = [[None] * n for _ in range(n)]
            for i in range(n):
                for j in range(i + 1, n):
                    p = self.P[i][j]
                    PB[i][j] = [[max((p[ri][rj] for rj in bits[m]), default=0)
                                 for m in range(16)] for ri in range(4)]
                    PB2[i][j] = [[max((p[ri][rj] for ri in bits[mi]
                                       for rj in bits[mj]), default=0)
                                  for mj in range(16)] for mi in range(16)]
            self._bounds = (UB, PB, PB2)
        return self._bounds
