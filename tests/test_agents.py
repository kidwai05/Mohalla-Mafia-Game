"""Tests: every agent plays legal moves; agents cannot see secrets; determinism."""
import dataclasses

import pytest

from mafia.agents import AGENTS, AgentParams, BayesianAgent, RandomAgent
from mafia.core.config import DETECTIVE, MAFIA
from mafia.core.events import Observation
from mafia.director import Director
from mafia.learning.simulate import by_team, play_game

ALL = list(AGENTS.values())


@pytest.mark.parametrize("cls", ALL, ids=lambda c: c.__name__)
def test_every_agent_plays_complete_legal_games(cls):
    """Game.apply_* / resolve_night raise on any illegal move, so finishing
    games proves legality across all roles and many situations."""
    games = 12 if cls.__name__ == "MonteCarloAgent" else 40
    for seed in range(games):
        r = play_game(seed, by_team(cls, cls))
        assert r.winner in ("town", "mafia") and 1 <= r.days <= 20


def test_agents_receive_only_an_observation_with_no_role_table():
    fields = {f.name for f in dataclasses.fields(Observation)}
    assert "roles" not in fields and "game" not in fields
    seen = []

    class Spy(BayesianAgent):
        def speak(self, obs, rnd):
            seen.append(obs)
            return super().speak(obs, rnd)

    Director.create(3, assign=lambda s, r: Spy).run_to_end()
    assert seen and all(isinstance(o, Observation) for o in seen)


def test_death_events_do_not_reveal_roles_by_default():
    d = Director.create(1, assign=lambda s, r: RandomAgent)
    d.run_to_end()
    deaths = [e for e in d.game.log if e.kind == "death"]
    assert deaths and all(e.role == -1 for e in deaths)


def test_mafia_agents_never_target_a_teammate():
    for seed in range(30):
        d = Director.create(seed, assign=by_team(RandomAgent, BayesianAgent))
        d.run_to_end()
        g = d.game
        for e in g.log:
            if e.kind in ("accuse", "vote") and g.roles[e.actor] == MAFIA \
                    and g.roles[e.target] == MAFIA:
                # allowed only as a deliberate bus-throw (vote), never an accusation
                assert e.kind == "vote"


def test_same_seed_same_game_for_every_agent():
    for cls in ALL[:3]:
        a = play_game(11, by_team(cls, BayesianAgent))
        b = play_game(11, by_team(cls, BayesianAgent))
        assert a == b


def test_bayesian_accusations_come_with_a_reason():
    d = Director.create(2, assign=lambda s, r: BayesianAgent)
    d.run_to_end()
    accusations = [e for e in d.game.log if e.kind == "accuse"]
    votes = [e for e in d.game.log if e.kind == "vote"]
    assert accusations and votes
    assert all(len(e.reason) > 15 for e in accusations + votes)


def test_detective_announces_a_found_mafia_with_its_real_result():
    """When a Bayesian Detective claims Mafia, the claim matches the true role
    (Detectives never lie)."""
    checked = 0
    for seed in range(60):
        d = Director.create(seed, assign=lambda s, r: BayesianAgent)
        d.run_to_end()
        g = d.game
        for e in g.log:
            if e.kind == "claim" and g.roles[e.actor] == DETECTIVE:
                assert (e.verdict == "mafia") == (g.roles[e.target] == MAFIA)
                checked += 1
    assert checked > 5


def test_agent_params_roundtrip_and_override():
    p = AgentParams()
    assert AgentParams.from_dict(p.to_dict()) == p
    assert p.with_(noise=0.5).noise == 0.5 and p.noise == 0.2


def test_changing_params_changes_behaviour():
    base = [play_game(s, by_team(BayesianAgent, BayesianAgent)).winner for s in range(30)]
    odd = AgentParams(noise=1.5)
    other = [play_game(s, by_team((BayesianAgent, {"params": odd}), BayesianAgent)).winner
             for s in range(30)]
    assert base != other


def test_bayesian_town_clearly_beats_random_and_heuristic_town():
    N = 80
    rate = lambda cls: sum(play_game(s, by_team(cls, BayesianAgent)).winner == "town"
                           for s in range(N)) / N
    r, h, b = rate(RandomAgent), rate(AGENTS["heuristic"]), rate(BayesianAgent)
    assert r < h < b
    assert b > 0.5
