"""features

Owner: Rida   Milestone: M3

FeatureExtractor: behaviour features per player per day, built ONLY from the
public event log (never from secret roles), so a model trained on them could
be used by a real player at the table.

DatasetLogger is the Director day_hook that writes one row per living player
per day: features, the label (is this player Mafia?) and the posterior of a
neutral public observer (exact Bayesian model, no private information) so the
learned models can be compared with it.
"""
from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from ..core.config import MAFIA
from ..core.events import Event

FEATURE_NAMES = (
    "day", "n_alive",
    "acc_made_today", "acc_made_total", "acc_recv_today", "acc_recv_total",
    "votes_cast", "votes_recv_today", "votes_recv_total", "abstains",
    "bandwagon_votes",          # voted for someone who already had votes
    "vote_with_majority",       # share of my votes that hit the day's top target
    "def_made", "def_recv",
    "claimed_det", "claims_made_mafia", "claims_made_innocent",
    "claimed_mafia_by_others", "claimed_innocent_by_others",
    "passes",
)
N_FEATURES = len(FEATURE_NAMES)


class FeatureExtractor:
    """features(log, n, alive, day) -> array (n, N_FEATURES), one row per seat."""

    def features(self, log: Sequence[Event], n: int, alive: Sequence[bool],
                 day: int) -> np.ndarray:
        F = {name: np.zeros(n) for name in FEATURE_NAMES}
        n_alive = float(sum(alive))
        by_day_votes: dict[int, list[Event]] = {}
        for e in log:
            if e.kind == "accuse":
                F["acc_made_total"][e.actor] += 1
                F["acc_recv_total"][e.target] += 1
                if e.day == day:
                    F["acc_made_today"][e.actor] += 1
                    F["acc_recv_today"][e.target] += 1
            elif e.kind == "vote":
                by_day_votes.setdefault(e.day, []).append(e)
                if e.target < 0:
                    F["abstains"][e.actor] += 1
                    continue
                F["votes_cast"][e.actor] += 1
                F["votes_recv_total"][e.target] += 1
                if e.day == day:
                    F["votes_recv_today"][e.target] += 1
            elif e.kind == "defend":
                F["def_made"][e.actor] += 1
                if e.target >= 0:
                    F["def_recv"][e.target] += 1
            elif e.kind == "claim":
                F["claimed_det"][e.actor] = 1
                if e.verdict == "mafia":
                    F["claims_made_mafia"][e.actor] += 1
                    F["claimed_mafia_by_others"][e.target] += 1
                else:
                    F["claims_made_innocent"][e.actor] += 1
                    F["claimed_innocent_by_others"][e.target] += 1
            elif e.kind == "pass":
                F["passes"][e.actor] += 1
        # bandwagon / majority: replay each day's votes in order
        agree = np.zeros(n)
        for votes in by_day_votes.values():
            tally: dict[int, int] = {}
            valid = [v for v in votes if v.target >= 0]
            for v in valid:
                if tally.get(v.target, 0) >= 1:
                    F["bandwagon_votes"][v.actor] += 1
                tally[v.target] = tally.get(v.target, 0) + 1
            if tally:
                top = max(tally, key=tally.get)
                for v in valid:
                    agree[v.actor] += v.target == top
        F["vote_with_majority"] = np.divide(
            agree, F["votes_cast"], out=np.zeros(n), where=F["votes_cast"] > 0)
        F["day"][:] = day
        F["n_alive"][:] = n_alive
        return np.stack([F[k] for k in FEATURE_NAMES], axis=1)


N_SYMBOLS = 24


def day_symbols(log: Sequence[Event], n: int, day: int) -> np.ndarray:
    """One discrete behaviour symbol (0..23) per seat for a single day, from
    public events only. This is the HMM's observation.

    symbol = ((acc * 2 + accused) * 2 + voted_on) * 2 + helped
      acc      0/1/2+ accusations the player made that day
      accused  1 if someone accused them or a Detective claim named them Mafia
      voted_on 1 if anyone voted for them
      helped   1 if they defended someone or made a Detective claim
    """
    acc = np.zeros(n, int)
    accused = np.zeros(n, int)
    voted_on = np.zeros(n, int)
    helped = np.zeros(n, int)
    for e in log:
        if e.day != day:
            continue
        if e.kind == "accuse":
            acc[e.actor] += 1
            accused[e.target] = 1
        elif e.kind == "claim":
            helped[e.actor] = 1
            if e.verdict == "mafia" and e.target >= 0:
                accused[e.target] = 1
        elif e.kind == "defend":
            helped[e.actor] = 1
        elif e.kind == "vote" and e.target >= 0:
            voted_on[e.target] = 1
    return ((np.minimum(acc, 2) * 2 + accused) * 2 + voted_on) * 2 + helped


class DatasetLogger:
    """Director day_hook: collects player-day rows for one game.

    rows: (game_seed, player, features..., sym, label, observer_p_mafia); `day` is a feature
    """

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.fx = FeatureExtractor()
        self.rows: list[np.ndarray] = []
        self._observer = None
        self._cursor = 0

    def _observer_belief(self, game):
        from ..belief.belief_model import BeliefModel
        if self._observer is None:
            b = BeliefModel(0, game.roles[0], game.n, game.config.n_mafia)
            b.ok[:] = True          # neutral observer: no private facts at all
            b.seat = -1             # so none of the events counts as "my own act"
            b._cache = None
            self._observer = b
        return self._observer

    def __call__(self, game, agents) -> None:
        obs = self._observer_belief(game)
        for e in game.log[self._cursor:]:
            obs.observe(e)
        self._cursor = len(game.log)
        p_mafia = obs.posterior().mafia
        X = self.fx.features(game.log, game.n, game.alive, game.day)
        sym = day_symbols(game.log, game.n, game.day)
        for i in range(game.n):
            if not game.alive[i]:
                continue
            self.rows.append(np.concatenate((
                [self.seed, i], X[i],
                [sym[i], float(game.roles[i] == MAFIA), p_mafia[i]])))

    def array(self) -> np.ndarray:
        return (np.stack(self.rows) if self.rows
                else np.zeros((0, len(COLUMNS))))


# column layout of the saved dataset
COLUMNS = ("seed", "player") + FEATURE_NAMES + ("sym", "is_mafia", "bayes_p")
