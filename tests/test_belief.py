"""Tests: hypotheses, likelihood updates, posterior sanity."""
import numpy as np
import pytest

from mafia.belief.belief_model import BeliefModel
from mafia.belief.hypotheses import count_hypotheses, get_hypotheses
from mafia.core.config import DETECTIVE, DOCTOR, MAFIA, VILLAGER
from mafia.core.events import Event


def test_hypothesis_counts_match_the_proposal():
    assert len(get_hypotheses(9, 2)) == 1512
    assert count_hypotheses(15, 4) == 150_150


def test_every_hypothesis_is_valid_and_unique():
    w = get_hypotheses(9, 2)
    assert w.shape == (1512, 9)
    for role, k in [(MAFIA, 2), (DOCTOR, 1), (DETECTIVE, 1), (VILLAGER, 5)]:
        assert ((w == role).sum(axis=1) == k).all()
    assert len({tuple(r) for r in w}) == 1512


def test_prior_constrained_by_own_role():
    assert BeliefModel(0, VILLAGER).n_consistent == 840     # 8!/(4!2!1!1!)
    assert BeliefModel(0, MAFIA, teammates=[3]).n_consistent == 42


def test_mafia_with_partner_knows_both_exactly():
    m = BeliefModel(0, MAFIA, teammates=[3]).posterior()
    assert m.mafia[0] == pytest.approx(1) and m.mafia[3] == pytest.approx(1)
    assert m.mafia.sum() == pytest.approx(2)


def test_uninformed_villager_prior_is_symmetric():
    p = BeliefModel(0, VILLAGER).posterior()
    others = p.mafia[1:]
    assert p.mafia[0] == 0
    assert np.allclose(others, 2 / 8)
    assert p.mafia.sum() == pytest.approx(2)
    assert p.detective.sum() == pytest.approx(1)
    assert p.doctor.sum() == pytest.approx(1)


def test_accusing_a_known_mafia_looks_town():
    """Villager's view. Seat 3 is revealed Mafia. If seat 5 accused seat 3, seat 5
    should look less like Mafia than if seat 5 had accused an innocent."""
    def model(target):
        m = BeliefModel(0, VILLAGER)
        m.observe(Event("death", 1, target=3, role=MAFIA, how="vote"))
        before = m.posterior().mafia[5]
        m.observe(Event("accuse", 1, actor=5, target=target))
        return before, m.posterior().mafia[5]

    p0, hit_mafia = model(3)
    _, hit_town = model(6)
    assert hit_mafia < p0 < hit_town


def test_detective_claim_of_mafia_raises_suspicion_of_target():
    m = BeliefModel(0, VILLAGER)
    before = m.posterior().mafia[4]
    m.observe(Event("claim", 1, actor=2, target=4, verdict="mafia"))
    assert m.posterior().mafia[4] > before


def test_second_claimant_lowers_trust_in_the_first():
    m = BeliefModel(0, VILLAGER)
    m.observe(Event("claim", 1, actor=2, target=4, verdict="mafia"))
    trust_alone = m.posterior().detective[2]
    m.observe(Event("claim", 1, actor=5, target=6, verdict="mafia"))
    assert m.posterior().detective[2] < trust_alone


def test_own_actions_are_not_evidence():
    m = BeliefModel(0, VILLAGER)
    before = m.logw.copy()
    m.observe(Event("accuse", 1, actor=0, target=4))
    assert np.array_equal(m.logw, before)


def test_revealed_role_is_a_hard_fact():
    m = BeliefModel(0, VILLAGER, n=9)
    m.observe(Event("death", 1, target=4, role=MAFIA, how="vote"))
    p = m.posterior()
    assert p.mafia[4] == pytest.approx(1)
    m2 = BeliefModel(0, VILLAGER)
    m2.observe(Event("death", 1, target=4, role=-1, how="vote"))   # hidden
    assert m2.n_consistent == 840


def test_probe_result_is_a_hard_fact():
    m = BeliefModel(0, DETECTIVE)
    m.observe_probe(4, True)
    assert m.posterior().mafia[4] == pytest.approx(1)
    m.observe_probe(5, False)
    assert m.posterior().mafia[5] == pytest.approx(0)


def test_posterior_weights_sum_to_one_after_lots_of_evidence():
    m = BeliefModel(0, VILLAGER)
    for k in range(1, 8):
        m.observe(Event("accuse", 1, actor=k, target=(k % 8) + 1))
        m.observe(Event("vote", 1, actor=k, target=((k + 2) % 8) + 1))
    assert m.weights().sum() == pytest.approx(1)
    assert (m.weights()[~m.ok] == 0).all()


def test_sampled_worlds_respect_constraints():
    m = BeliefModel(0, MAFIA, teammates=[3])
    worlds = m.sample_worlds(200, np.random.default_rng(0))
    assert worlds.shape == (200, 9)
    assert (worlds[:, 0] == MAFIA).all() and (worlds[:, 3] == MAFIA).all()


def test_top_world_is_a_legal_world():
    m = BeliefModel(0, VILLAGER)
    m.observe(Event("claim", 1, actor=2, target=4, verdict="mafia"))
    world, p = m.top_world()
    assert world[0] == VILLAGER and 0 < p < 1
