"""NightPlanner: expectimax with alpha-beta pruning for the night game.

Owner: Fatema   Milestone: M2

The night is a contest the two sides play without seeing each other's move, so
neither can be modelled as an omniscient opponent. Instead the side doing the
planning is a MAX node and the other side's hidden choice is a CHANCE node whose
probabilities come from the planner's belief:

  Mafia kill   MAX(victim)  -> CHANCE(was the victim protected?)
               P(protected) = sum over seats i of P(i is the Doctor, from the
               belief) * P(Doctor i protects this victim, from a protect model)
  Doctor save  MAX(protect) -> CHANCE(whom did the Mafia kill?)
               P(kill v) from the belief (the Mafia avoids its own members and
               prefers valuable Town roles)

Both are searched over `horizon` nights. After each chance outcome the belief is
updated by Bayes' rule (a save tells you the Doctor is likely someone who would
protect that player; it also forbids protecting them again next night).

Pruning is the standard bound-based "Star1" rule for chance nodes: with every
night's gain in [0, max_worth], the window passed to each child is tightened
using the best and worst the remaining outcomes could still add. Tests check
that pruned and unpruned search return the same value.

Values are in "Town strength" units: killing / saving a Detective is worth
w_det, a Doctor w_doc, anyone else w_vil, weighted by the belief about who they are.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from ..belief.belief_model import Posterior
from ..core.events import Observation

INF = float("inf")


@dataclass(frozen=True)
class PlannerConfig:
    horizon: int = 2          # nights to look ahead
    beta: float = 2.0         # how strongly the protect/kill models favour valuable players
    self_bonus: float = 1.5   # a Doctor is this much more likely to protect itself
    w_det: float = 3.0
    w_doc: float = 2.0
    w_vil: float = 1.0
    prune: bool = True


@dataclass
class PlanResult:
    action: int
    value: float
    expanded: int             # states evaluated (MAX nodes)


def seat_worth(post: Posterior, seat: int, cfg: PlannerConfig) -> float:
    det, doc = float(post.detective[seat]), float(post.doctor[seat])
    return (cfg.w_det * det + cfg.w_doc * doc
            + cfg.w_vil * max(0.0, 1.0 - det - doc))


# ------------------------------------------------------------------- engine
class Engine:
    """Generic expectimax over a game exposing actions / outcomes / bound."""

    def __init__(self, game, prune: bool = True) -> None:
        self.game, self.prune, self.expanded = game, prune, 0

    def search(self, state, nights: int):
        acts = self.game.actions(state)
        best_a, best = None, -INF
        for a in acts:
            lo = best if self.prune else -INF
            v = self._chance(state, a, nights, lo, INF)
            if v > best:
                best_a, best = a, v
        self.expanded += 1
        return best_a, (best if best_a is not None else 0.0)

    def _value(self, state, nl, alpha, beta) -> float:
        self.expanded += 1
        if nl == 0:
            return 0.0
        acts = self.game.actions(state)
        if not acts:
            return 0.0
        best = -INF
        for a in acts:
            lo = max(alpha, best) if self.prune else -INF
            v = self._chance(state, a, nl, lo, beta if self.prune else INF)
            if v > best:
                best = v
            if self.prune and best >= beta:
                break
        return best

    def _chance(self, state, action, nl, alpha, beta) -> float:
        outs = self.game.outcomes(state, action)
        ub = self.game.bound(nl - 1)
        rest_hi = [0.0] * (len(outs) + 1)     # most the later outcomes can still add
        rest_lo = [0.0] * (len(outs) + 1)     # least they must add
        for j in range(len(outs) - 1, -1, -1):
            p, g, _ = outs[j]
            rest_hi[j] = rest_hi[j + 1] + p * (g + ub)
            rest_lo[j] = rest_lo[j + 1] + p * g
        acc = 0.0
        for j, (p, g, child) in enumerate(outs):
            if self.prune:
                a_j = (alpha - acc - rest_hi[j + 1]) / p - g
                b_j = (beta - acc - rest_lo[j + 1]) / p - g
            else:
                a_j, b_j = -INF, INF
            v = self._value(child, nl - 1, a_j, b_j)
            if self.prune:
                if v <= a_j:       # fail low: whole action cannot beat alpha
                    return acc + p * (g + v) + rest_hi[j + 1]
                if v >= b_j:       # fail high
                    return acc + p * (g + v) + rest_lo[j + 1]
            acc += p * (g + v)
        return acc


# -------------------------------------------------------------------- games
class KillGame:
    """Mafia's view. state = (alive, doc, forbidden): doc[k] is P(alive[k] is the
    Doctor); forbidden is a seat the Doctor cannot protect tonight (-1 if unknown)."""

    def __init__(self, worth: dict, team: frozenset, cfg: PlannerConfig) -> None:
        self.worth, self.team, self.cfg = worth, team, cfg
        self.max_worth = max((w for s, w in worth.items() if s not in team),
                             default=0.0)
        top = max(cfg.w_det, 1e-9)
        # how appealing each seat looks to a Doctor choosing whom to guard
        self.appeal = {s: (cfg.w_vil if s in team else w) / top
                       for s, w in worth.items()}

    def bound(self, nl: int) -> float:
        return nl * self.max_worth

    def actions(self, state):
        alive, _, _ = state
        return sorted((v for v in alive if v not in self.team),
                      key=lambda v: (-self.worth[v], v))

    def _protect_probs(self, alive, forbidden, i):
        """P(Doctor at seat i protects each alive seat)."""
        c = self.cfg
        w = [0.0 if s == forbidden else
             math.exp(c.beta * self.appeal[s]) * (c.self_bonus if s == i else 1.0)
             for s in alive]
        z = sum(w)
        return [x / z for x in w] if z > 0 else [0.0] * len(w)

    def outcomes(self, state, v):
        alive, doc, forb = state
        iv = alive.index(v)
        pv = [self._protect_probs(alive, forb, i)[iv] for i in alive]
        p_saved = sum(d * q for d, q in zip(doc, pv))
        p_killed = 1.0 - p_saved
        outs = []
        if p_killed > 1e-12:
            keep = [k for k, s in enumerate(alive) if s != v]
            outs.append((p_killed, self.worth[v],
                         (tuple(alive[k] for k in keep),
                          tuple(doc[k] * (1 - pv[k]) / p_killed for k in keep), -1)))
        if p_saved > 1e-12:
            outs.append((p_saved, 0.0,
                         (alive, tuple(d * q / p_saved for d, q in zip(doc, pv)), v)))
        return outs


class ProtectGame:
    """Doctor's view. state = (alive, me_alive, forbidden). kill_prob[v] is the
    Doctor's belief that the Mafia targets v."""

    def __init__(self, me: int, worth: dict, mafia_prob: dict,
                 cfg: PlannerConfig) -> None:
        self.me, self.worth, self.mafia_prob, self.cfg = me, worth, mafia_prob, cfg
        self.max_worth = max(worth.values(), default=0.0)

    def bound(self, nl: int) -> float:
        return nl * self.max_worth

    def actions(self, state):
        alive, me_alive, forb = state
        if not me_alive:
            return []
        return sorted((s for s in alive if s != forb),
                      key=lambda s: (-self.worth[s], s))

    def outcomes(self, state, p):
        alive, me_alive, forb = state
        top = max(self.cfg.w_det, 1e-9)
        w = {v: (1.0 - self.mafia_prob[v]) * math.exp(self.cfg.beta * self.worth[v] / top)
             for v in alive}
        z = sum(w.values())
        outs = []
        for v in sorted(alive, key=lambda s: -w[s]):
            q = w[v] / z if z > 0 else 0.0
            if q <= 1e-12:
                continue
            if v == p:
                outs.append((q, self.worth[p], (alive, me_alive, p)))
            else:
                outs.append((q, 0.0, (tuple(s for s in alive if s != v),
                                      me_alive and v != self.me, -1)))
        return outs


# ------------------------------------------------------------------ planner
class NightPlanner:
    def __init__(self, config: Optional[PlannerConfig] = None) -> None:
        self.cfg = config or PlannerConfig()

    def plan_kill(self, obs: Observation, post: Posterior,
                  forbidden: int = -1) -> PlanResult:
        """Best victim for a Mafia player. `forbidden` = the seat the Doctor just
        saved last night (they cannot protect it again), if known."""
        team = frozenset({obs.seat, *obs.teammates})
        alive = tuple(obs.alive_ids)
        worth = {s: seat_worth(post, s, self.cfg) for s in alive}
        doc = tuple(float(post.doctor[s]) for s in alive)
        game = KillGame(worth, team, self.cfg)
        eng = Engine(game, self.cfg.prune)
        a, v = eng.search((alive, doc, forbidden), self.cfg.horizon)
        return PlanResult(a if a is not None else -1, v, eng.expanded)

    def plan_protect(self, obs: Observation, post: Posterior) -> PlanResult:
        """Best seat for the Doctor to protect (never last night's choice)."""
        alive = tuple(obs.alive_ids)
        worth = {s: seat_worth(post, s, self.cfg) for s in alive}
        mafia = {s: float(post.mafia[s]) for s in alive}
        game = ProtectGame(obs.seat, worth, mafia, self.cfg)
        eng = Engine(game, self.cfg.prune)
        a, v = eng.search((alive, True, obs.last_protect), self.cfg.horizon)
        return PlanResult(a if a is not None else -1, v, eng.expanded)
