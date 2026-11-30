"""hmm

Owner: Rida   Milestone: M3

HMMModel: a two-state hidden Markov model per player. The hidden state is a
behaviour mode (0 = Town-like, 1 = Mafia-like); the observation each day is one
of 24 discrete behaviour symbols (see features.day_symbols). Parameters are
learned with Baum-Welch (EM) on self-play logs, started from role-labelled
counts. Forward filtering gives P(Mafia-like | the days seen so far); a small
logistic (Platt) layer turns that into a calibrated P(Mafia).

HMMAgent ('Watcher'): a Bayesian-style player whose suspicion is that filtered
probability, so it tracks how a player's behaviour changes over the days.
"""
from __future__ import annotations

import json
import os
from typing import Optional, Sequence

import numpy as np

from ..core.events import Observation
from ..learning.features import N_SYMBOLS, day_symbols
from .learned import LearnedBeliefAgent

K = 2
EPS = 1e-12


class HMMModel:
    def __init__(self, pi, A, B, platt=(1.0, 0.0, 0.0)) -> None:
        self.pi = np.asarray(pi, float)          # (2,)
        self.A = np.asarray(A, float)            # (2, 2) rows sum to 1
        self.B = np.asarray(B, float)            # (2, N_SYMBOLS)
        self.platt = tuple(platt)                # (w_logit, w_day, bias)

    # -------------------------------------------------- forward filtering
    def filter_groups(self, X: np.ndarray) -> np.ndarray:
        """X: (N, L) int symbols, all sequences the same length L.
        Returns (N, L): P(state = Mafia-like | symbols 0..t) for every t."""
        N, L = X.shape
        out = np.zeros((N, L))
        a = self.pi * self.B[:, X[:, 0]].T
        a /= a.sum(1, keepdims=True) + EPS
        out[:, 0] = a[:, 1]
        for t in range(1, L):
            a = (a @ self.A) * self.B[:, X[:, t]].T
            a /= a.sum(1, keepdims=True) + EPS
            out[:, t] = a[:, 1]
        return out

    def filter_one(self, symbols: Sequence[int]) -> np.ndarray:
        return self.filter_groups(np.asarray(symbols, int)[None, :])[0]

    def calibrate(self, p_state: float, day: int) -> float:
        w, wd, b = self.platt
        z = np.log(np.clip(p_state, 1e-6, 1 - 1e-6)
                   / (1 - np.clip(p_state, 1e-6, 1 - 1e-6)))
        return float(1 / (1 + np.exp(-(w * z + wd * day + b))))

    # ---------------------------------------------------------- save / load
    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            json.dump({"pi": self.pi.tolist(), "A": self.A.tolist(),
                       "B": self.B.tolist(), "platt": list(self.platt)}, f)

    @classmethod
    def load(cls, path: str) -> "HMMModel":
        with open(path) as f:
            d = json.load(f)
        return cls(d["pi"], d["A"], d["B"], d["platt"])


_CACHE: dict = {}


def _load(path: str) -> Optional[HMMModel]:
    if path not in _CACHE:
        _CACHE[path] = HMMModel.load(path) if os.path.exists(path) else None
    return _CACHE[path]


class HMMAgent(LearnedBeliefAgent):
    name = "HMM"
    technique = "Hidden Markov model (forward filtering of each player's behaviour)"

    def __init__(self, seat, seed=0, params=None, model_path="models/hmm.json"):
        super().__init__(seat, seed, params)
        self.model_path = model_path

    def p_mafia(self, obs: Observation) -> Optional[np.ndarray]:
        model = _load(self.model_path)
        if model is None or obs.day < 1:
            return None
        days = range(1, obs.day + 1)
        syms = np.stack([day_symbols(obs.log, obs.n, d) for d in days], axis=1)
        p = np.zeros(obs.n)
        for i in range(obs.n):
            p[i] = model.calibrate(model.filter_one(syms[i])[-1], obs.day)
        return p
