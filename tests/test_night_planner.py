"""Tests: expectimax night planner (Mafia kill, Doctor protect) and alpha-beta."""
import random

import numpy as np
import pytest

from mafia.belief.belief_model import Posterior
from mafia.solvers.night_planner import (Engine, KillGame, NightPlanner,
                                         PlannerConfig, ProtectGame, seat_worth)


class Obs:
    def __init__(self, seat, alive, teammates=(), last_protect=-1):
        self.seat, self.alive_ids = seat, list(alive)
        self.teammates, self.last_protect = tuple(teammates), last_protect


def post(det=(), doc=(), maf=(), n=6):
    z = lambda a: np.array(list(a) or [0.0] * n, dtype=float)   # noqa: E731
    return Posterior(z(maf), z(det), z(doc))


def random_post(rng, n=7):
    det = np.array([rng.random() for _ in range(n)]); det /= det.sum()
    doc = np.array([rng.random() for _ in range(n)]); doc /= doc.sum()
    maf = np.array([rng.random() for _ in range(n)]); maf = maf / maf.sum() * 2
    return Posterior(np.minimum(maf, 1), det, doc)


# ------------------------------------------------- alpha-beta is sound
@pytest.mark.parametrize("horizon", [1, 2, 3])
def test_pruned_value_equals_plain_expectimax_for_the_mafia(horizon):
    rng = random.Random(horizon)
    saved = 0
    for _ in range(60):
        n = rng.randint(4, 8)
        alive = sorted(rng.sample(range(n), rng.randint(4, n))) if n > 4 else list(range(n))
        me = alive[0]
        team = (alive[1],) if rng.random() < 0.5 else ()
        o = Obs(me, alive, team)
        P = random_post(rng, n)
        forb = rng.choice([-1] + alive)
        v = {}
        for prune in (True, False):
            r = NightPlanner(PlannerConfig(horizon=horizon, prune=prune)).plan_kill(o, P, forb)
            v[prune] = r
        assert v[True].value == pytest.approx(v[False].value, abs=1e-9)
        assert v[True].expanded <= v[False].expanded
        saved += v[False].expanded - v[True].expanded
    assert saved > 0                               # pruning actually happens


@pytest.mark.parametrize("horizon", [1, 2, 3])
def test_pruned_value_equals_plain_expectimax_for_the_doctor(horizon):
    rng = random.Random(100 + horizon)
    saved = 0
    for _ in range(60):
        n = rng.randint(4, 8)
        alive = sorted(rng.sample(range(n), rng.randint(4, n)))
        o = Obs(alive[0], alive, last_protect=rng.choice([-1] + alive[1:]))
        P = random_post(rng, n)
        rs = {pr: NightPlanner(PlannerConfig(horizon=horizon, prune=pr)).plan_protect(o, P)
              for pr in (True, False)}
        assert rs[True].value == pytest.approx(rs[False].value, abs=1e-9)
        assert rs[True].expanded <= rs[False].expanded
        saved += rs[False].expanded - rs[True].expanded
    assert saved >= 0


def test_the_chosen_action_is_optimal_under_plain_search():
    """With pruning the best action may differ only by an exact tie."""
    rng = random.Random(7)
    for _ in range(40):
        n = 7
        alive = list(range(n))
        o = Obs(0, alive, (1,))
        P = random_post(rng, n)
        cfg = PlannerConfig(horizon=2)
        pruned = NightPlanner(cfg).plan_kill(o, P)
        # value of the pruned search's action, evaluated without pruning
        worth = {s: seat_worth(P, s, cfg) for s in alive}
        game = KillGame(worth, frozenset({0, 1}), cfg)
        state = (tuple(alive), tuple(float(P.doctor[s]) for s in alive), -1)
        eng = Engine(game, prune=False)
        val = eng._chance(state, pruned.action, 2, -np.inf, np.inf)
        assert val == pytest.approx(pruned.value, abs=1e-9)


# --------------------------------------------------- Mafia behaviour
def test_mafia_kills_the_likely_detective_when_no_doctor_can_save_them():
    o = Obs(0, range(6), (1,))
    P = post(det=[0, 0, 0.1, 0.8, 0.05, 0.05], doc=[0] * 6)
    assert NightPlanner().plan_kill(o, P).action == 3


def test_mafia_never_targets_itself_or_a_partner():
    rng = random.Random(3)
    for _ in range(50):
        alive = list(range(7))
        o = Obs(2, alive, (4,))
        a = NightPlanner().plan_kill(o, random_post(rng, 7)).action
        assert a in alive and a not in (2, 4)


def test_mafia_avoids_a_victim_the_doctor_will_surely_guard():
    """Seat 3 is the likely Detective but the Doctor is surely seat 4 and (with a
    strong model) always guards the most valuable player. Seat 2 is a safer kill."""
    n = 6
    cfg = PlannerConfig(horizon=1, beta=8.0, self_bonus=0.01)
    P = post(det=[0, 0, 0.3, 0.7, 0, 0], doc=[0, 0, 0, 0, 1.0, 0], n=n)
    greedy = NightPlanner(PlannerConfig(horizon=1, beta=0.0)).plan_kill(Obs(0, range(n), (1,)), P)
    wary = NightPlanner(cfg).plan_kill(Obs(0, range(n), (1,)), P)
    assert greedy.action == 3          # no model of the Doctor: take the best player
    assert wary.action != 3            # Doctor model: the best player is guarded


def test_a_previous_save_forbids_protecting_that_player_again():
    n = 6
    cfg = PlannerConfig(horizon=1, beta=8.0, self_bonus=0.01)
    P = post(det=[0, 0, 0.3, 0.7, 0, 0], doc=[0, 0, 0, 0, 1.0, 0], n=n)
    unaware = NightPlanner(cfg).plan_kill(Obs(0, range(n), (1,)), P, forbidden=-1)
    aware = NightPlanner(cfg).plan_kill(Obs(0, range(n), (1,)), P, forbidden=3)
    assert unaware.action != 3 and aware.action == 3   # 3 was saved last night: safe now


def test_outcome_probabilities_sum_to_one():
    rng = random.Random(1)
    cfg = PlannerConfig()
    alive = tuple(range(6))
    P = random_post(rng, 6)
    worth = {s: seat_worth(P, s, cfg) for s in alive}
    kg = KillGame(worth, frozenset({0}), cfg)
    state = (alive, tuple(float(P.doctor[s]) for s in alive), -1)
    for v in kg.actions(state):
        assert sum(p for p, _, _ in kg.outcomes(state, v)) == pytest.approx(1.0)
        for p, _, (a, doc, _) in kg.outcomes(state, v):
            assert sum(doc) <= 1 + 1e-9 and len(a) == len(doc)
    pg = ProtectGame(0, worth, {s: float(P.mafia[s]) for s in alive}, cfg)
    for p_ in pg.actions((alive, True, -1)):
        assert sum(p for p, _, _ in pg.outcomes((alive, True, -1), p_)) == pytest.approx(1.0)


# --------------------------------------------------- Doctor behaviour
def test_doctor_never_repeats_last_nights_protection():
    rng = random.Random(5)
    for _ in range(50):
        alive = list(range(7))
        last = rng.choice(alive)
        a = NightPlanner().plan_protect(Obs(0, alive, last_protect=last),
                                        random_post(rng, 7)).action
        assert a != last and a in alive


def test_doctor_protects_the_likely_detective_over_a_villager():
    n = 6
    P = post(det=[0, 0, 0, 0.9, 0.05, 0.05], doc=[1, 0, 0, 0, 0, 0],
             maf=[0, 0.5, 0.5, 0.0, 0.5, 0.5], n=n)
    assert NightPlanner().plan_protect(Obs(0, range(n)), P).action == 3


def test_deeper_search_visits_more_nodes():
    rng = random.Random(2)
    o, P = Obs(0, range(7), (1,)), random_post(rng, 7)
    e = [NightPlanner(PlannerConfig(horizon=h, prune=False)).plan_kill(o, P).expanded
         for h in (1, 2, 3)]
    assert e[0] < e[1] < e[2]


# -------------------------------------------- agent that uses the planner
def test_csp_agent_plays_complete_games_with_planned_nights():
    from mafia.agents import CSPAgent, BayesianAgent
    from mafia.learning.simulate import by_team, play_game
    for seed in range(15):
        r = play_game(seed, by_team(CSPAgent, CSPAgent))
        assert r.winner in ("town", "mafia")
        r = play_game(seed, by_team(BayesianAgent, CSPAgent))
        assert r.winner in ("town", "mafia")


def test_csp_agent_explains_its_votes_with_the_search_result():
    from mafia.agents import CSPAgent
    from mafia.director import Director
    d = Director.create(4, assign=lambda s, r: CSPAgent)
    d.run_to_end()
    reasons = [e.reason for e in d.game.log if e.kind == "vote"]
    assert reasons and all(len(r) > 20 for r in reasons)
