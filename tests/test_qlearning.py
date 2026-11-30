"""Milestone 5 (Rida): Q-learning agent, Q-table and trainer."""
import numpy as np
import pytest

from mafia.agents import AGENTS, QLearningAgent
from mafia.agents.qlearning import (ACTIONS, N_ACTIONS, N_STATES, QTable,
                                    state_index)
from mafia.learning.simulate import by_team, play_game


def test_registered():
    assert AGENTS["qlearning"] is QLearningAgent
    assert N_ACTIONS == len(ACTIONS) == 4 and N_STATES == 324


def test_state_index_covers_range_without_collisions():
    seen = set()
    for top in (0.1, 0.4, 0.6, 0.9):
        for second in (0.0, 0.5, 0.85):
            for votes in (0, 1, 3):
                for day in (1, 2, 5):
                    for alive in (4, 6, 9):
                        s = state_index(top, min(second, top), votes, day, alive)
                        assert 0 <= s < N_STATES
                        seen.add(s)
    assert len(seen) > 50


def test_learn_moves_values_toward_the_reward():
    t = QTable()
    t.learn([[(5, 1), (7, 2)]], won=True)
    assert t.q[7, 2] > 0 and t.q[5, 1] > 0 and t.n[7, 2] == 1
    t2 = QTable()
    t2.q[7, 2] = 0.9
    t2.n[7, 2] = 50
    t2.learn([[(7, 2)]], won=False)
    assert t2.q[7, 2] < 0.9


def test_greedy_ties_go_to_action_zero():
    assert QTable().greedy(10) == 0
    t = QTable()
    t.q[10, 2] = 0.5
    assert t.greedy(10) == 2


def test_save_load_roundtrip(tmp_path):
    t = QTable()
    t.learn([[(3, 1), (4, 0)]], won=True)
    p = str(tmp_path / "q.json")
    t.save(p)
    u = QTable.load(p)
    assert np.allclose(t.q, u.q, atol=1e-4) and (t.n == u.n).all()


def test_untrained_agent_plays_exactly_like_bayesian():
    B = AGENTS["bayesian"]
    for s in range(15):
        a = play_game(s, by_team((QLearningAgent, {"table": QTable()}), B))
        b = play_game(s, by_team(B, B))
        assert (a.winner, a.days) == (b.winner, b.days)


def test_missing_table_file_falls_back_to_bayesian(tmp_path):
    B = AGENTS["bayesian"]
    kw = {"table_path": str(tmp_path / "none.json")}
    a = play_game(4, by_team((QLearningAgent, kw), B))
    b = play_game(4, by_team(B, B))
    assert (a.winner, a.days) == (b.winner, b.days)


@pytest.mark.parametrize("eps", [0.0, 1.0])
def test_agent_finishes_games(eps):
    for s in range(4):
        r = play_game(s, by_team((QLearningAgent, {"table": QTable(),
                                                   "epsilon": eps}),
                                 AGENTS["bayesian"]))
        assert r.winner in ("town", "mafia")


def test_training_records_one_decision_per_vote():
    sink = []
    t = QTable()
    play_game(2, by_team((QLearningAgent, {"table": t, "epsilon": 0.5,
                                           "train": True, "sink": sink}),
                         AGENTS["bayesian"]))
    assert len(sink) == 7                       # 7 Town seats
    assert any(a.trace for a in sink)
    for a in sink:
        for s, act in a.trace:
            assert 0 <= s < N_STATES and 0 <= act < N_ACTIONS


def test_tiny_training_run_saves_files(tmp_path):
    from mafia.learning import qtrainer
    h = qtrainer.train(40, block=20, eval_every=20, eval_games=5,
                       out_table=str(tmp_path / "q.json"),
                       out_history=str(tmp_path / "h.json"), progress=None)
    assert len(h["blocks"]) == 2 and len(h["checkpoints"]) == 3
    assert QTable.load(str(tmp_path / "q.json")).n.sum() > 0
    assert qtrainer.plot_curve(str(tmp_path / "h.json"),
                               str(tmp_path / "c.png")).endswith("c.png")
    assert "second suspect" in qtrainer.policy_summary(
        QTable.load(str(tmp_path / "q.json")), min_visits=1)
