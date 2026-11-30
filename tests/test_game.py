"""Tests: rules, night resolution, voting, win conditions, seed reproducibility."""
from collections import Counter

import pytest

from mafia.core.config import (DETECTIVE, DOCTOR, MAFIA, VILLAGER, GameConfig)
from mafia.core.events import Speech, Vote
from mafia.core.game import Game


def seat_of(g, role, k=0):
    return [i for i, r in enumerate(g.roles) if r == role][k]


def night_game(seed=3, **kw):
    g = Game(seed=seed, **kw)
    g.start_night()
    return g


# ------------------------------------------------------------------ the deal
def test_deal_has_the_right_roles():
    g = Game(seed=1)
    assert Counter(g.roles) == {VILLAGER: 5, MAFIA: 2, DOCTOR: 1, DETECTIVE: 1}
    assert len(g.names) == 9 and len(set(g.names)) == 9


def test_same_seed_same_deal_different_seed_differs():
    assert Game(seed=5).roles == Game(seed=5).roles
    assert Game(seed=5).names == Game(seed=5).names
    assert len({Game(seed=s).roles for s in range(20)}) > 10


@pytest.mark.parametrize("role", [VILLAGER, MAFIA, DOCTOR, DETECTIVE])
def test_human_can_hold_any_role_in_seat_zero(role):
    for seed in range(5):
        g = Game(seed=seed, human_name="Ali", human_role=role)
        assert g.roles[0] == role and g.names[0] == "Ali"
        assert Counter(g.roles) == {VILLAGER: 5, MAFIA: 2, DOCTOR: 1, DETECTIVE: 1}


def test_human_name_never_duplicates_an_ai_name():
    for seed in range(30):
        g = Game(seed=seed, human_name="Hira")
        assert len(set(g.names)) == 9


def test_config_validation():
    with pytest.raises(ValueError):
        GameConfig(n=4, n_mafia=2)          # Mafia would start with parity
    with pytest.raises(ValueError):
        GameConfig(n=9, n_mafia=0)
    assert GameConfig(n=15, n_mafia=4).n_villagers == 9


# -------------------------------------------------------------------- night
def test_unprotected_kill_kills_and_hides_role_by_default():
    g = night_game()
    victim = seat_of(g, VILLAGER)
    res = g.resolve_night(kill=victim, protect=-1)
    assert res.victim == victim and not res.saved
    assert not g.alive[victim]
    death = [e for e in g.log if e.kind == "death"][0]
    assert death.role == -1 and death.how == "night"


def test_reveal_roles_option_shows_the_role():
    g = Game(GameConfig(reveal_roles=True), seed=3)
    g.start_night()
    victim = seat_of(g, DETECTIVE)
    g.resolve_night(kill=victim)
    assert [e for e in g.log if e.kind == "death"][0].role == DETECTIVE


def test_doctor_save_cancels_the_kill():
    g = night_game()
    victim = seat_of(g, VILLAGER)
    res = g.resolve_night(kill=victim, protect=victim)
    assert res.saved and res.victim is None and g.alive[victim]
    assert [e.kind for e in g.log] == ["save"]


def test_mafia_cannot_kill_a_teammate_or_the_dead():
    g = night_game()
    with pytest.raises(ValueError):
        g.resolve_night(kill=seat_of(g, MAFIA))
    g2 = night_game()
    g2.alive[seat_of(g2, VILLAGER)] = False
    with pytest.raises(ValueError):
        g2.resolve_night(kill=seat_of(g2, VILLAGER))


def test_doctor_cannot_protect_the_same_player_two_nights_running():
    g = night_game()
    a, b = seat_of(g, VILLAGER, 0), seat_of(g, VILLAGER, 1)
    g.resolve_night(kill=b, protect=a)
    g.start_night()
    with pytest.raises(ValueError):
        g.resolve_night(kill=seat_of(g, VILLAGER, 2), protect=a)


def test_detective_probe_is_private_and_correct():
    g = night_game()
    det = seat_of(g, DETECTIVE)
    maf = seat_of(g, MAFIA)
    res = g.resolve_night(kill=seat_of(g, VILLAGER), probe=maf)
    assert res.probe.mafia is True and res.probe.target == maf
    assert g.observation(det).probes == (res.probe,)
    other = seat_of(g, VILLAGER, 1)
    assert g.observation(other).probes == ()
    assert not any(hasattr(e, "probe") for e in g.log)


def test_night_event_records_who_the_victim_had_accused():
    g = night_game()
    v = seat_of(g, VILLAGER, 0)
    t = seat_of(g, VILLAGER, 1)
    g.day = 1
    g.apply_speech(v, Speech("accuse", t, why="x"))
    g.start_night()
    g.resolve_night(kill=v)
    night = [e for e in g.log if e.kind == "night"][0]
    assert night.accused == (t,)


# --------------------------------------------------------------------- day
def test_speech_validation():
    g = night_game()
    g.resolve_night(kill=seat_of(g, VILLAGER))
    a = g.alive_ids()[0]
    with pytest.raises(ValueError):
        g.apply_speech(a, Speech("accuse", a))                 # self
    with pytest.raises(ValueError):
        g.apply_speech(a, Speech("claim", g.alive_ids()[1], verdict="maybe"))
    with pytest.raises(ValueError):
        g.apply_speech(a, Speech("accuse", seat_of(g, VILLAGER)))  # dead
    g.apply_speech(a, Speech("stand", g.alive_ids()[1]))       # no event
    assert not any(e.kind == "stand" for e in g.log)


def test_reply_with_counter_logs_an_accusation():
    g = night_game()
    g.resolve_night(kill=seat_of(g, VILLAGER))
    a, b = g.alive_ids()[:2]
    g.apply_speech(a, Speech("reply", b, counter=(b, "because")))
    e = g.log[-1]
    assert (e.kind, e.actor, e.target, e.reason) == ("accuse", a, b, "because")


def test_tally_majority_tie_and_abstain():
    g = night_game()
    g.resolve_night(kill=seat_of(g, VILLAGER))
    a, b, c, d = g.alive_ids()[:4]
    r = g.tally([(a, b), (c, b), (d, a)])
    assert r.eliminated == b and not g.alive[b] and not r.tie
    g2 = night_game()
    g2.resolve_night(kill=seat_of(g2, VILLAGER))
    a, b, c, d = g2.alive_ids()[:4]
    r = g2.tally([(a, b), (c, d)])
    assert r.eliminated is None and r.tie
    r = g2.tally([(a, -1), (c, -1)])
    assert r.eliminated is None and not r.tie


def test_abstain_logs_no_vote_event():
    g = night_game()
    g.resolve_night(kill=seat_of(g, VILLAGER))
    a = g.alive_ids()[0]
    g.apply_vote(a, Vote(-1))
    assert not any(e.kind == "vote" for e in g.log)


# ---------------------------------------------------------------- win checks
def test_town_wins_when_no_mafia_alive():
    g = Game(seed=2)
    assert g.winner() is None
    for i in g.seats_with(MAFIA):
        g.alive[i] = False
    assert g.winner() == "town"


def test_mafia_wins_at_parity_not_before():
    g = Game(seed=2)
    town = [i for i in g.alive_ids() if g.roles[i] != MAFIA]
    for i in town[:4]:           # 3 town + 2 mafia: not yet
        g.alive[i] = False
    assert g.winner() is None
    g.alive[town[4]] = False     # 2 town + 2 mafia: parity
    assert g.winner() == "mafia"


# --------------------------------------------------------------- observation
def test_observation_never_leaks_other_roles():
    g = Game(seed=4)
    for seat in range(9):
        o = g.observation(seat)
        assert o.role == g.roles[seat]
        assert not hasattr(o, "roles")
        if o.role == MAFIA:
            assert set(o.teammates) == set(g.seats_with(MAFIA)) - {seat}
        else:
            assert o.teammates == ()
        if o.role != DOCTOR:
            assert o.last_protect == -1
        if o.role != DETECTIVE:
            assert o.probes == ()
