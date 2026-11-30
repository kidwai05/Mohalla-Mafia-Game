"""MonteCarloAgent ("Gambler"): determinization + random rollouts.

Owner: Fatema   Milestone: M1 (proposal lists it in the first batch)

To pick a vote it samples worlds from its belief, removes each candidate in
turn, plays random games to the end, and chooses the candidate that gives its
own team the best win rate. Everything except the Town vote is inherited from
BayesianAgent.
"""
from __future__ import annotations

import random
from typing import Optional, Sequence

import numpy as np

from ..core.config import DOCTOR, MAFIA
from ..core.events import Observation, Vote
from .bayesian import BayesianAgent
from .params import AgentParams


def random_playout(roles: Sequence[int], alive: list[bool], first_out: int,
                   rng: random.Random, max_days: int = 20) -> bool:
    """Play one random game from a known world. True if Town wins.

    Today's vote removes `first_out`; after that, nights kill a random Town
    player (the Doctor saves with chance 1/alive) and day votes are uniform.
    """
    alive = list(alive)
    alive[first_out] = False
    for _ in range(max_days):
        live = [i for i, a in enumerate(alive) if a]
        maf = [i for i in live if roles[i] == MAFIA]
        if not maf:
            return True
        if len(maf) >= len(live) - len(maf):
            return False
        victims = [i for i in live if roles[i] != MAFIA]
        v = rng.choice(victims)
        doctor_alive = any(roles[i] == DOCTOR for i in live)
        if not (doctor_alive and rng.random() < 1.0 / len(live)):
            alive[v] = False
        live = [i for i, a in enumerate(alive) if a]
        maf = [i for i in live if roles[i] == MAFIA]
        if not maf:
            return True
        if len(maf) >= len(live) - len(maf):
            return False
        alive[rng.choice(live)] = False
    return False


class MonteCarloAgent(BayesianAgent):
    name = "Monte Carlo"
    technique = "Sampled worlds + random rollouts (determinization)"

    def __init__(self, seat: int, seed: int = 0,
                 params: Optional[AgentParams] = None,
                 n_worlds: int = 24, n_candidates: int = 4) -> None:
        super().__init__(seat, seed, params)
        self.n_worlds = n_worlds
        self.n_candidates = n_candidates

    def vote(self, obs: Observation,
             votes: Sequence[tuple[int, int]]) -> Vote:
        if obs.role == MAFIA:
            return super().vote(obs, votes)
        B = self.beliefs(obs)
        others = [j for j in obs.alive_ids if j != self.seat]
        cands = sorted(others, key=lambda j: -B.mafia[j])[:self.n_candidates]
        if len(cands) < 2:
            return super().vote(obs, votes)

        worlds = self.belief.sample_worlds(self.n_worlds, self.nprng)
        alive = list(obs.alive)
        wins = {c: 0 for c in cands}
        for w in worlds:
            roles = [int(x) for x in w]
            for c in cands:
                wins[c] += random_playout(roles, alive, c, self.rng)
        ranked = sorted(cands, key=lambda c: (-wins[c], -B.mafia[c]))
        best = ranked[0]
        rate = round(100 * wins[best] / len(worlds))
        why = (f"I drew {len(worlds)} possible worlds from my beliefs and played "
               f"random games to the end. With {obs.names[best]} voted out, Town "
               f"won {rate}% of them"
               f"{', the best of my top ' + str(len(cands)) + ' suspects' if len(cands) > 1 else ''}.")
        return Vote(best, why)
