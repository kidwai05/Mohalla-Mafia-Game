"""CSPAgent ("Logician"): constraint search for votes, expectimax for the night.

Owner: Fatema   Milestone: M2

Town vote:  1. PROVE it. If the hard facts (my own Detective results) force a
               seat to be Mafia in every consistent world, vote it and say so.
            2. Otherwise run A* for the single most likely arrangement of roles
               and vote the most suspicious Mafia in that arrangement.
Night:      Mafia kills and the Doctor protects using the NightPlanner
            (expectimax with alpha-beta). The Detective probes as BayesianAgent does.
Speech, replies and the Mafia's day play are inherited from BayesianAgent.
"""
from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from ..core.config import MAFIA
from ..core.events import Observation, Vote
from ..solvers.night_planner import NightPlanner, PlannerConfig
from ..solvers.problem import WorldProblem
from ..solvers.world_solver import csp_forced_mafia, solve_astar
from .bayesian import BayesianAgent
from .params import AgentParams
from .reasoning import why_accuse


class CSPAgent(BayesianAgent):
    name = "CSP / Search"
    technique = "A* + CSP for the most likely world; expectimax at night"

    def __init__(self, seat: int, seed: int = 0,
                 params: Optional[AgentParams] = None,
                 planner: Optional[PlannerConfig] = None) -> None:
        super().__init__(seat, seed, params)
        self.planner = NightPlanner(planner)
        self._last_kill: Optional[tuple[int, int]] = None   # (night, target)

    def reset(self, obs: Observation) -> None:
        super().reset(obs)
        self._last_kill = None

    # ---------------------------------------------------------------- voting
    def vote(self, obs: Observation,
             votes: Sequence[tuple[int, int]]) -> Vote:
        if obs.role == MAFIA:
            return super().vote(obs, votes)
        me, nm = self.seat, obs.names
        problem = WorldProblem.from_observation(obs, self.params)
        live = lambda s: s != me and obs.alive[s]               # noqa: E731

        forced = [s for s in csp_forced_mafia(problem) if live(s)]
        if forced:
            t = forced[0]
            return Vote(t, f"This is not a guess: every arrangement of roles that "
                           f"fits what I know makes {nm[t]} Mafia.")

        res = solve_astar(problem)
        if res.world is None:
            return super().vote(obs, votes)
        cands = [s for s in range(obs.n) if res.world[s] == MAFIA and live(s)]
        if not cands:
            return super().vote(obs, votes)
        B = self.beliefs(obs)
        t = max(cands, key=lambda s: (B.mafia[s], -s))
        k = np.flatnonzero((self.belief.worlds == np.array(res.world)).all(axis=1))
        p = float(self.belief.weights()[k[0]]) if len(k) else float("nan")
        names = " and ".join(nm[s] for s in cands)
        why = (f"Searching every arrangement of roles, the single most likely one "
               f"(about {p:.0%} on its own) makes {names} Mafia. {nm[t]} is the one "
               f"I can act on.")
        return Vote(t, why)

    # ----------------------------------------------------------------- night
    def night_kill(self, obs: Observation) -> int:
        forbidden = -1
        if self._last_kill and self._last_kill[0] == obs.day - 1 and any(
                e.kind == "save" and e.day == obs.day - 1 for e in obs.log):
            forbidden = self._last_kill[1]       # my target was saved: not again
        res = self.planner.plan_kill(obs, self.beliefs(obs), forbidden)
        if res.action < 0 or res.action in self.team or not obs.alive[res.action]:
            return super().night_kill(obs)
        self._last_kill = (obs.day, res.action)
        return res.action

    def night_protect(self, obs: Observation) -> int:
        res = self.planner.plan_protect(obs, self.beliefs(obs))
        if res.action < 0 or res.action == obs.last_protect:
            return super().night_protect(obs)
        return res.action
