"""LearnedBeliefAgent: a BayesianAgent whose P(Mafia) comes from a learned model.

Owner: Rida   Milestone: M3

Subclasses implement p_mafia(obs) -> array of P(Mafia) per seat (or None when
their model file is missing, in which case the agent plays as the plain Bayesian
agent). Hard facts the agent knows for certain (its own role, its Mafia partner,
Detective probe results) always override the learned estimate. Detective and
Doctor probabilities still come from the exact Bayesian posterior.
Everything else (speech, voting, night moves, "Because" reasons) is inherited.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from ..belief.belief_model import Posterior
from ..core.config import MAFIA
from ..core.events import Observation
from .bayesian import BayesianAgent


class LearnedBeliefAgent(BayesianAgent):
    def p_mafia(self, obs: Observation) -> Optional[np.ndarray]:
        raise NotImplementedError

    def beliefs(self, obs: Observation) -> Posterior:
        base = super().beliefs(obs)
        p = self.p_mafia(obs)
        if p is None:
            return base
        p = np.clip(np.asarray(p, dtype=float), 0.005, 0.995)
        p[self.seat] = 1.0 if obs.role == MAFIA else 0.0
        for t in obs.teammates:
            p[t] = 1.0
        for r in obs.probes:
            p[r.target] = 1.0 if r.mafia else 0.0
        return Posterior(p, base.detective, base.doctor)
