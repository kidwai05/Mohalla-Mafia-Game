"""Tests: WorldProblem, DFS / BFS / A* / CSP agree on the most likely world."""
import numpy as np
import pytest

from mafia.belief.belief_model import BeliefModel
from mafia.core.config import DETECTIVE, MAFIA, VILLAGER
from mafia.core.events import Event, Observation
from mafia.solvers.benchmark import (collect_positions, compare_solvers,
                                     scaling_problems)
from mafia.solvers.problem import SCALE, WorldProblem
from mafia.solvers.world_solver import (SOLVERS, csp_forced_mafia,
                                        csp_possible_roles, csp_satisfiable,
                                        solve_astar, solve_bfs, solve_bruteforce,
                                        solve_csp, solve_dfs)


@pytest.fixture(scope="module")
def positions():
    return collect_positions(100)


@pytest.fixture(scope="module")
def problems(positions):
    return [WorldProblem.from_observation(o) for o in positions]


def belief_from(obs: Observation) -> BeliefModel:
    """Rebuild exactly what the live agent's belief holds."""
    m = BeliefModel(obs.seat, obs.role, obs.n, obs.n_mafia, teammates=obs.teammates)
    for e in obs.log:
        m.observe(e)
    for r in obs.probes:
        m.observe_probe(r.target, r.mafia)
    return m


def obs_with(log, seat=0, role=VILLAGER, n=9, n_mafia=2, **kw):
    return Observation(seat=seat, role=role, day=1, phase="day", n_mafia=n_mafia,
                       names=tuple(f"P{i}" for i in range(n)),
                       alive=(True,) * n, log=tuple(log), **kw)


# ------------------------------------------------------- the M2 criterion
def test_all_four_solvers_return_the_same_world_on_100_positions(problems):
    assert len(problems) == 100
    for p in problems:
        ref = solve_bruteforce(p)
        for name, fn in SOLVERS.items():
            r = fn(p)
            assert r.world == ref.world, name
            assert r.score == ref.score, name
            assert p.is_consistent(list(r.world))


def test_positions_cover_every_viewpoint_and_both_reveal_modes(positions):
    assert {o.role for o in positions} == {0, 1, 2, 3}
    assert any(e.kind == "death" and e.role >= 0 for o in positions for e in o.log)
    assert any(e.kind == "death" and e.role < 0 for o in positions for e in o.log)


def test_solver_world_is_the_belief_models_most_probable_world(positions, problems):
    """The strongest check: the search answer is the argmax of the BeliefModel."""
    for obs, p in zip(positions, problems):
        m = belief_from(obs)
        w = m.weights()
        world = solve_bruteforce(p).world
        k = np.flatnonzero((m.worlds == np.array(world)).all(axis=1))
        assert len(k) == 1
        assert w[k[0]] == pytest.approx(w.max(), rel=1e-6)


def test_problem_scores_match_belief_log_weights_for_every_world(positions, problems):
    for obs, p in list(zip(positions, problems))[::7]:
        m = belief_from(obs)
        ok = m.ok
        scores = np.array([p.log_score(tuple(int(x) for x in w))
                           for w in m.worlds[ok]])
        assert np.allclose(scores - scores.max(),
                           m.logw[ok] - m.logw[ok].max(), atol=1e-6)


def test_hard_facts_become_domains():
    probes = (__import__("mafia.core.events", fromlist=["ProbeResult"])
              .ProbeResult(1, 4, True),)
    obs = obs_with([Event("death", 1, target=6, role=VILLAGER, how="vote")],
                   seat=0, role=DETECTIVE, probes=probes)
    p = WorldProblem.from_observation(obs)
    assert p.domains[0] == 1 << DETECTIVE
    assert p.domains[4] == 1 << MAFIA
    assert p.domains[6] == 1 << VILLAGER
    assert p.counts == (5, 2, 1, 1)


def test_own_events_are_not_evidence():
    p = WorldProblem.from_observation(obs_with([Event("accuse", 1, actor=0, target=3)]))
    assert not p.pair.any() and not p.unary.any()


def test_defending_yourself_becomes_a_unary_term():
    p = WorldProblem.from_observation(obs_with([Event("defend", 1, actor=3, target=3)]))
    assert not p.pair.any() and p.unary[3].any()


# ----------------------------------------------------------- tie-breaking
def test_ties_resolve_to_the_lexicographically_smallest_world():
    p = WorldProblem.from_observation(obs_with([]))     # no evidence: massive ties
    worlds = {fn(p).world for fn in [*SOLVERS.values(), solve_bruteforce]}
    assert len(worlds) == 1
    w = worlds.pop()
    assert w == tuple(sorted(w))                         # 0,0,0,0,0,1,1,2,3 style


# -------------------------------------------------------- search behaviour
def test_dfs_and_bfs_visit_exactly_the_same_nodes(problems):
    dp = bp = 0
    for p in problems[:30]:
        d, b = solve_dfs(p), solve_bfs(p)
        assert d.expanded == b.expanded and d.generated == b.generated
        dp, bp = dp + d.peak, bp + b.peak
    # BFS holds a whole level at once. On a tiny, nearly forced tree DFS can
    # briefly hold more siblings, so memory is compared in aggregate.
    assert bp > 3 * dp


def test_astar_expands_far_fewer_nodes_than_uninformed_search(problems):
    a = sum(solve_astar(p).expanded for p in problems)
    d = sum(solve_dfs(p).expanded for p in problems)
    assert a < d / 5


def test_csp_never_visits_more_nodes_than_dfs(problems):
    for p in problems:
        assert solve_csp(p).expanded <= solve_dfs(p).expanded


def test_csp_forward_checking_prunes_dead_ends():
    """Seat 5 is proven not Mafia, seat 6 proven Mafia, my role is fixed: DFS
    wanders into dead ends that propagation never visits."""
    from mafia.core.events import ProbeResult
    obs = obs_with([], seat=0, role=DETECTIVE,
                   probes=(ProbeResult(1, 6, True), ProbeResult(1, 5, False)))
    p = WorldProblem.from_observation(obs)
    assert solve_csp(p).expanded < solve_dfs(p).expanded
    assert solve_csp(p).world == solve_dfs(p).world == solve_astar(p).world


def test_compare_solvers_table(problems):
    rows = {r.solver: r for r in compare_solvers(problems[:20])}
    assert all(r.agree == r.positions for r in rows.values())
    assert rows["A*"].mean_expanded < rows["DFS"].mean_expanded
    assert rows["BFS"].mean_peak > rows["DFS"].mean_peak


def test_solvers_scale_to_other_table_sizes():
    for n in (5, 7, 11):
        for p in scaling_problems(n, 2):
            ref = solve_bruteforce(p)
            for fn in SOLVERS.values():
                assert fn(p).world == ref.world


def test_unsatisfiable_problem_returns_no_world():
    from mafia.core.events import ProbeResult
    # my own role is Detective, yet a probe claims seat 0 (me) is Mafia
    obs = obs_with([], seat=0, role=DETECTIVE,
                   probes=(ProbeResult(1, 0, True),))
    p = WorldProblem.from_observation(obs)
    for fn in [*SOLVERS.values(), solve_bruteforce]:
        assert fn(p).world is None


# ----------------------------------------------------------------- proofs
def test_csp_proves_mafia_from_hard_facts():
    from mafia.core.events import ProbeResult
    obs = obs_with([], seat=0, role=DETECTIVE, probes=(ProbeResult(1, 4, True),))
    p = WorldProblem.from_observation(obs)
    assert csp_forced_mafia(p) == [4]
    roles = csp_possible_roles(p)
    assert roles[4] == {MAFIA} and MAFIA in roles[3] and roles[0] == {DETECTIVE}


def test_csp_proves_the_last_mafia_by_counting():
    """Two Mafia exist; one is confirmed by a probe and the rest of the table is
    cleared, so the last unknown seat must be Mafia."""
    from mafia.core.events import ProbeResult
    probes = tuple(ProbeResult(1, s, s == 4) for s in (1, 2, 3, 4, 5, 6, 7))
    obs = obs_with([], seat=0, role=DETECTIVE, probes=probes)
    p = WorldProblem.from_observation(obs)
    assert set(csp_forced_mafia(p)) == {4, 8}


def test_nothing_is_provable_without_hard_facts():
    p = WorldProblem.from_observation(obs_with([Event("accuse", 1, actor=2, target=3)]))
    assert csp_forced_mafia(p) == []
    assert csp_satisfiable(p)
