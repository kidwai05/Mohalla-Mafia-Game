"""supervised

Owner: Rida   Milestone: M3

SupervisedAgent ('Statistician'): P(Mafia) from a classifier trained on
self-play logs (models/classifier.pkl, built by mafia.learning.train_supervised).
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np

from ..core.events import Observation
from ..learning.features import FeatureExtractor
from .learned import LearnedBeliefAgent

_MODEL = {}


def _load(path: str = "models/classifier.pkl"):
    if path not in _MODEL:
        if os.path.exists(path):
            from ..learning.train_supervised import load_classifier
            _MODEL[path] = load_classifier(path)["model"]
        else:
            _MODEL[path] = None
    return _MODEL[path]


class SupervisedAgent(LearnedBeliefAgent):
    name = "Supervised"
    technique = "Supervised learning (classifier trained on self-play logs)"

    def __init__(self, seat, seed=0, params=None, model_path="models/classifier.pkl"):
        super().__init__(seat, seed, params)
        self.model_path = model_path
        self._fx = FeatureExtractor()

    def p_mafia(self, obs: Observation) -> Optional[np.ndarray]:
        model = _load(self.model_path)
        if model is None or obs.day < 1:
            return None
        X = self._fx.features(obs.log, obs.n, obs.alive, obs.day)
        return model.predict_proba(X)[:, 1]
