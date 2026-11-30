"""qlearning

Owner: Rida   Milestone: M5

QLearningAgent ('Rookie'): a Bayesian-style player whose DAY VOTE is chosen by a
tabular Q-learning policy instead of a fixed rule. Everything else (speech,
night moves, "Because" reasons) is inherited from BayesianAgent.

State (324 states) - discretised belief features, known to the voter:
    top      P(Mafia) of the most suspicious player        4 buckets
    gap      lead of that player over the runner-up        3 buckets
    votes    votes already cast on that player (0, 1, 2+)  3 buckets
    day      day 1, 2, 3+                                  3 buckets
    alive    5 or fewer, 6-7, 8-9 players alive            3 buckets
Actions (4):
    0 top suspect         the Bayesian rule (so an UNTRAINED agent == Bayesian)
    1 second suspect      hedge against a wrong top suspect
    2 join leading vote   follow the crowd (falls back to action 0 if no votes)
    3 abstain             refuse to vote
As Mafia the agent plays exactly like the Bayesian agent (only the Town vote is
learned). The trainer is mafia.learning.qtrainer.
"""
from __future__ import annotations

import json
import os
import random
from typing import Optional, Sequence

import numpy as np

from ..core.config import MAFIA
from ..core.events import Observation, Vote
from .bayesian import BayesianAgent
from .reasoning import first_sentence, why_accuse

ACTIONS = ("top suspect", "second suspect", "join leading vote", "abstain")
N_ACTIONS = len(ACTIONS)
N_STATES = 4 * 3 * 3 * 3 * 3
QTABLE_PATH = "models/qtable.json"


class QTable:
    """Q-values and visit counts for every (state, action)."""

    def __init__(self, gamma: float = 1.0, alpha_min: float = 0.02) -> None:
        self.q = np.zeros((N_STATES, N_ACTIONS))
        self.n = np.zeros((N_STATES, N_ACTIONS), dtype=np.int64)
        self.gamma = gamma
        self.alpha_min = alpha_min

    def greedy(self, s: int) -> int:
        return int(np.argmax(self.q[s]))          # ties -> action 0

    def learn(self, traces: Sequence[Sequence[tuple[int, int]]], won: bool) -> None:
        """Q-learning backups for one finished game. Reward is 1 for a Town win
        and 0 for a loss, given only at the end, so each agent's decisions are
        backed up from the last one to the first."""
        reward = 1.0 if won else 0.0
        for trace in traces:
            for t in range(len(trace) - 1, -1, -1):
                s, a = trace[t]
                target = (reward if t == len(trace) - 1
                          else self.gamma * self.q[trace[t + 1][0]].max())
                self.n[s, a] += 1
                alpha = max(self.alpha_min, 1.0 / self.n[s, a])
                self.q[s, a] += alpha * (target - self.q[s, a])

    def visited_states(self) -> int:
        return int((self.n.sum(1) > 0).sum())

    def save(self, path: str = QTABLE_PATH) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            json.dump({"actions": ACTIONS, "q": np.round(self.q, 5).tolist(),
                       "n": self.n.tolist(), "gamma": self.gamma}, f)

    @classmethod
    def load(cls, path: str = QTABLE_PATH) -> "QTable":
        with open(path) as f:
            d = json.load(f)
        t = cls(gamma=d.get("gamma", 1.0))
        t.q = np.array(d["q"], dtype=float)
        t.n = np.array(d["n"], dtype=np.int64)
        return t


_CACHE: dict = {}


def _default_table(path: str) -> QTable:
    if path not in _CACHE:
        _CACHE[path] = QTable.load(path) if os.path.exists(path) else QTable()
    return _CACHE[path]


def state_index(top: float, second: float, votes_on_top: int, day: int,
                n_alive: int) -> int:
    b_top = 0 if top < .25 else 1 if top < .5 else 2 if top < .75 else 3
    gap = top - second
    b_gap = 0 if gap < .1 else 1 if gap < .3 else 2
    b_votes = min(votes_on_top, 2)
    b_day = min(max(day, 1), 3) - 1
    b_alive = 0 if n_alive <= 5 else 1 if n_alive <= 7 else 2
    return (((b_top * 3 + b_gap) * 3 + b_votes) * 3 + b_day) * 3 + b_alive


class QLearningAgent(BayesianAgent):
    name = "Q-learning"
    technique = "Reinforcement learning (tabular Q-learning on the day vote)"

    def __init__(self, seat: int, seed: int = 0, params=None,
                 table: Optional[QTable] = None, epsilon: float = 0.0,
                 train: bool = False, sink: Optional[list] = None,
                 table_path: str = QTABLE_PATH) -> None:
        super().__init__(seat, seed, params)
        self.table = table if table is not None else _default_table(table_path)
        self.epsilon = epsilon
        self.train = train
        self.trace: list[tuple[int, int]] = []
        self._qrng = random.Random(seed * 7919 + seat + 1234)   # never touches self.rng
        if sink is not None:
            sink.append(self)

    def vote(self, obs: Observation, votes: Sequence[tuple[int, int]]) -> Vote:
        if obs.role == MAFIA:
            return super().vote(obs, votes)
        me = self.seat
        B = self.beliefs(obs)
        A = obs.alive_ids
        others = [j for j in A if j != me]
        if not others:
            return Vote(-1, "")
        cnt: dict[int, int] = {}
        for _, t in votes:
            if t >= 0:
                cnt[t] = cnt.get(t, 0) + 1
        score = {j: float(B.mafia[j]) + 0.08 * cnt.get(j, 0) for j in others}
        ranked = sorted(others, key=lambda j: -score[j])
        pm = sorted((float(B.mafia[j]) for j in others), reverse=True)
        s = state_index(pm[0], pm[1] if len(pm) > 1 else 0.0,
                        cnt.get(ranked[0], 0), obs.day, len(A))

        if self._qrng.random() < self.epsilon:
            a = self._qrng.randrange(N_ACTIONS)
        else:
            a = self.table.greedy(s)
        if self.train:
            self.trace.append((s, a))

        nm = obs.names
        if a == 0:
            return super().vote(obs, votes)
        if a == 3:
            return Vote(-1, "I don't have enough to go on yet, so I'm not "
                            "voting for anyone.")
        if a == 1 and len(ranked) > 1:
            target = ranked[1]
            why = (f"{nm[ranked[0]]} looks most suspicious, but I'm not sure "
                   f"enough to bet on it. " + first_sentence(
                       why_accuse(self.rng, obs, me, target, B)))
        else:                                   # action 2 (or 1 with no runner-up)
            lead = max(others, key=lambda j: (cnt.get(j, 0), score[j]))
            if a == 2 and cnt.get(lead, 0) > 0:
                target = lead
                c = cnt[lead]
                why = (f"{c} vote{'s' if c > 1 else ''} already on {nm[target]}, "
                       f"and that fits what I've seen. "
                       + first_sentence(why_accuse(self.rng, obs, me, target, B)))
            else:
                return super().vote(obs, votes)
        return Vote(target, why)
