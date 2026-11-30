"""evolved

Owner: Rida   Milestone: M4

EvolvedAgent ('Veteran'): the Bayesian agent playing with AgentParams found by
the genetic algorithm (models/ga_params.json, built by mafia.learning.genetic).
AgentParams itself lives in mafia.core.params (every tunable number, one place).
If the file is missing it plays with the hand-set defaults.
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .bayesian import BayesianAgent
from .params import AgentParams

GA_PARAMS_PATH = "models/ga_params.json"


def load_evolved_params(path: str = GA_PARAMS_PATH) -> Optional[AgentParams]:
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return AgentParams.from_dict(json.load(f)["params"])


class EvolvedAgent(BayesianAgent):
    name = "Evolved"
    technique = "Genetic algorithm (evolved likelihoods and behaviour parameters)"

    def __init__(self, seat: int, seed: int = 0,
                 params: Optional[AgentParams] = None,
                 params_path: str = GA_PARAMS_PATH) -> None:
        super().__init__(seat, seed, params or load_evolved_params(params_path))
