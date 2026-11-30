"""BeliefModel: a posterior over every role assignment.

Owner: Fatema   Milestone: M1

Hard facts (own role, Mafia partner, revealed roles, Detective results) remove
worlds. Soft evidence (accusations, votes, claims) re-weights the rest.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

import numpy as np

from ..core.params import AgentParams
from ..core.config import MAFIA
from ..core.events import Event
from .hypotheses import get_hypotheses, indicators
from .likelihood import EVIDENCE_KINDS, log_likelihood


@dataclass(frozen=True)
class Posterior:
    """Per-seat probabilities."""
    mafia: np.ndarray
    detective: np.ndarray
    doctor: np.ndarray


class BeliefModel:
    def __init__(self, seat: int, role: int, n: int = 9, n_mafia: int = 2,
                 params: Optional[AgentParams] = None,
                 teammates: Iterable[int] = ()) -> None:
        self.seat = seat
        self.n = n
        self.params = params or AgentParams()
        self.worlds = get_hypotheses(n, n_mafia)
        self._ind = indicators(n, n_mafia)
        self.logw = np.zeros(len(self.worlds))
        self.ok = np.ones(len(self.worlds), dtype=bool)
        self._cache: Optional[np.ndarray] = None
        self.constrain(seat, role)
        for t in teammates:
            self.constrain(t, MAFIA)

    # --------------------------------------------------------- hard facts
    def constrain(self, seat: int, role: int) -> None:
        self.ok &= self.worlds[:, seat] == role
        self._cache = None

    def constrain_mafia(self, seat: int, is_mafia: bool) -> None:
        self.ok &= (self.worlds[:, seat] == MAFIA) == is_mafia
        self._cache = None

    # ------------------------------------------------------- soft evidence
    def observe(self, ev: Event) -> None:
        if ev.kind == "death":
            if ev.role >= 0:
                self.constrain(ev.target, ev.role)
            return
        if ev.kind not in EVIDENCE_KINDS:
            return
        if ev.actor == self.seat:       # my own acts tell me nothing
            return
        ll = log_likelihood(ev, self.worlds, self.params)
        if ll is not None:
            self.logw += ll
            self._cache = None

    def observe_probe(self, target: int, is_mafia: bool) -> None:
        self.constrain_mafia(target, is_mafia)

    # ------------------------------------------------------------- queries
    @property
    def n_consistent(self) -> int:
        return int(self.ok.sum())

    def weights(self) -> np.ndarray:
        """Normalised probability of each world (0 for ruled-out worlds)."""
        if self._cache is None:
            if not self.ok.any():
                raise RuntimeError("belief is contradictory: no world left")
            x = np.where(self.ok, self.logw, -np.inf)
            w = np.exp(x - x.max())
            self._cache = w / w.sum()
        return self._cache

    def posterior(self) -> Posterior:
        w = self.weights()
        return Posterior(w @ self._ind[0], w @ self._ind[1], w @ self._ind[2])

    def top_world(self) -> tuple[np.ndarray, float]:
        w = self.weights()
        k = int(np.argmax(w))
        return self.worlds[k], float(w[k])

    def sample_worlds(self, k: int, rng: np.random.Generator) -> np.ndarray:
        """k role assignments drawn from the posterior, shape (k, n)."""
        idx = rng.choice(len(self.worlds), size=k, p=self.weights())
        return self.worlds[idx]
