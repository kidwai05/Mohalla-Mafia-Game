"""supervised_human

SupervisedHumanAgent ('Apprentice'): the Supervised brain's twin, but its classifier was
trained on games HUMANS played (models/classifier_human.pkl, built by
mafia.learning.train_human) instead of only on simulated self-play.

Until that file exists the agent plays as the plain Bayesian agent, and the roster keeps
it out of the lineup (see roster.available), so it never shows up untrained.
"""
from __future__ import annotations

from pathlib import Path

from .supervised import SupervisedAgent

MODEL_FILE = str(Path(__file__).resolve().parents[2] / "models" / "classifier_human.pkl")


class SupervisedHumanAgent(SupervisedAgent):
    name = "Supervised (human)"
    technique = "Supervised learning (classifier trained on human-played games)"
    model_file = MODEL_FILE

    def __init__(self, seat, seed=0, params=None, model_path=MODEL_FILE):
        super().__init__(seat, seed, params, model_path)
