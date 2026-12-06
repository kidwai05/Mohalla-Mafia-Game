"""Characters: which brain sits in which seat, and what to call it.

Owner: Fatema   Milestone: M5

Every brain registered in mafia.agents.AGENTS is picked up automatically, so
Rida's HMM / supervised / evolved / Q-learning agents appear in the lineup (and
on the reveal screen) as soon as she adds them to the registry under the keys
below. Unknown keys still work; they just get a generic archetype name.
"""
from __future__ import annotations

import os
import random
from typing import Callable

from .agents import AGENTS
from .agents.base import Agent

# key -> display name on the reveal screen
ARCHETYPES = {
    "bayesian": "The Analyst",
    "csp": "The Logician",
    "montecarlo": "The Gambler",
    "hmm": "The Watcher",
    "supervised": "The Statistician",
    "supervised_human": "The Apprentice",
    "evolved": "The Veteran",
    "qlearning": "The Rookie",
    "heuristic": "The Gossip",
    "random": "The Wildcard",
}
BASELINES = ("heuristic", "random")
# order in which brains are handed out
PRIORITY = ("bayesian", "csp", "montecarlo", "hmm", "supervised", "supervised_human", "evolved",
            "qlearning", "heuristic", "random")
MODES = ("mixed", "bayesian")

# The cast of neighbours a player can pick from: key -> the name used in the game.
# Which brain and which role each one gets is NOT decided here: it is dealt from the
# game seed, fresh every game (see lineup() and Game).
CHARACTERS = (("penguin", "Penguin"), ("panda", "Panda"), ("pig", "Pig"),
              ("sheep", "Sheep"), ("frog", "Frog"), ("owl", "Owl"),
              ("lion", "Lion"), ("cow", "Cow"), ("fox", "Fox"))
CHARACTER_KEYS = tuple(k for k, _ in CHARACTERS)
CHARACTER_NAMES = dict(CHARACTERS)
MIN_PLAYERS, MAX_PLAYERS = 6, 9          # 2 Mafia + Doctor + Detective + at least 2 Villagers


def _ready(key: str) -> bool:
    """A brain that needs a trained model file is only dealt in once that file exists."""
    f = getattr(AGENTS[key], "model_file", None)
    return f is None or os.path.exists(f)


def registered() -> list[str]:
    """Every registered brain, in dealing order."""
    known = [k for k in PRIORITY if k in AGENTS]
    return known + [k for k in AGENTS if k not in known]


def available() -> list[str]:
    """Registered brains that can actually be dealt into a game right now."""
    return [k for k in registered() if _ready(k)]


def key_of(agent: Agent) -> str:
    for k, cls in AGENTS.items():
        if type(agent) is cls:
            return k
    return type(agent).__name__


def archetype_of(agent: Agent) -> str:
    return ARCHETYPES.get(key_of(agent), agent.name)


def lineup(seed: int, n_ai: int, mode: str = "mixed") -> list[str]:
    """Brain key for each AI seat. "mixed": every brain appears at least once
    (baselines only once each), then strong brains repeat to fill the table, all
    shuffled by the game seed. "bayesian": the prototype's all-Bayesian table."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if mode == "bayesian":
        return ["bayesian"] * n_ai
    keys = available()
    strong = [k for k in keys if k not in BASELINES]
    base = [k for k in keys if k in BASELINES]
    seq = (strong + base)[:n_ai]
    i = 0
    while len(seq) < n_ai:
        seq.append(strong[i % len(strong)])
        i += 1
    random.Random(seed ^ 0xC0DE).shuffle(seq)
    return seq


def make_assign(seed: int, human: bool, mode: str = "mixed", n: int = 9
                ) -> tuple[Callable, list[str]]:
    """(assign function for Director.create, lineup keys by AI seat order)."""
    keys = lineup(seed, n - 1 if human else n, mode)
    offset = 1 if human else 0
    return (lambda seat, role: AGENTS[keys[seat - offset]]), keys
