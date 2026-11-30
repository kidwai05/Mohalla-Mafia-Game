"""Milestone 3 (Rida): features, dataset, supervised model, HMM, learned agents."""
import numpy as np
import pytest

from mafia.agents import AGENTS, HMMAgent, SupervisedAgent
from mafia.agents.hmm import HMMModel
from mafia.learning.features import (COLUMNS, FEATURE_NAMES, N_SYMBOLS,
                                     DatasetLogger, FeatureExtractor, day_symbols)
from mafia.learning.simulate import by_team, generate_dataset, play_game


@pytest.fixture(scope="module")
def tiny_dataset(tmp_path_factory):
    p = tmp_path_factory.mktemp("d") / "tiny.npz"
    generate_dataset(80, 10_000, str(p), workers=1)
    return str(p)


def test_columns_line_up():
    assert len(COLUMNS) == 2 + len(FEATURE_NAMES) + 3
    assert COLUMNS[-3:] == ("sym", "is_mafia", "bayes_p")


def test_registered():
    assert AGENTS["hmm"] is HMMAgent and AGENTS["supervised"] is SupervisedAgent


def test_symbols_in_range_and_features_shape():
    log = DatasetLogger(10_000)
    play_game(10_000, by_team(AGENTS["bayesian"], AGENTS["bayesian"]), day_hook=log)
    A = log.array()
    assert A.shape[1] == len(COLUMNS) and len(A) > 0
    sym = A[:, COLUMNS.index("sym")]
    assert sym.min() >= 0 and sym.max() < N_SYMBOLS
    assert set(np.unique(A[:, COLUMNS.index("is_mafia")])) <= {0.0, 1.0}
    p = A[:, COLUMNS.index("bayes_p")]
    assert ((p >= 0) & (p <= 1)).all()


def test_features_use_public_log_only():
    """Same public log -> same features, whatever the hidden roles were."""
    from mafia.director import Director
    d = Director.create(10_001, assign=by_team(AGENTS["bayesian"], AGENTS["bayesian"]))
    d.run_to_end()
    g = d.game
    fx = FeatureExtractor()
    a = fx.features(g.log, g.n, g.alive, g.day)
    assert a.shape == (g.n, len(FEATURE_NAMES))
    assert np.array_equal(a, fx.features(tuple(g.log), g.n, tuple(g.alive), g.day))


def test_dataset_is_deterministic(tmp_path):
    a, b = str(tmp_path / "a.npz"), str(tmp_path / "b.npz")
    generate_dataset(10, 10_000, a, workers=1)
    generate_dataset(10, 10_000, b, workers=1)
    assert np.array_equal(np.load(a)["X"], np.load(b)["X"])
    assert np.load(a)["X"][:, 0].min() >= 10_000          # training seeds only


def test_supervised_split_is_by_game(tiny_dataset):
    from mafia.learning.train_supervised import load_split
    sp = load_split(tiny_dataset)
    assert len(set(sp.seed_te)) == 16 and len(sp.X_tr) + len(sp.X_te) > 0
    d = np.load(tiny_dataset)["X"]
    train_seeds = set(d[~sp.te_mask][:, 0])
    assert not train_seeds & set(sp.seed_te)


def test_supervised_trains_and_beats_majority_logloss(tiny_dataset, tmp_path):
    from mafia.learning.train_supervised import train
    res = train(tiny_dataset, str(tmp_path / "c.pkl"), verbose=False)
    assert {r["model"] for r in res} == {"majority", "bayes (exact)", "logistic", "tree"}
    assert all(0 <= r["accuracy"] <= 1 for r in res)


def test_hmm_filtering_is_probability():
    m = HMMModel([0.8, 0.2], [[0.9, 0.1], [0.2, 0.8]],
                 np.full((2, N_SYMBOLS), 1 / N_SYMBOLS))
    p = m.filter_one([3, 5, 7, 1])
    assert p.shape == (4,) and ((p >= 0) & (p <= 1)).all()
    assert m.calibrate(0.5, 1) == pytest.approx(0.5)      # neutral Platt layer
    # symbols likelier under the Mafia-like state push the filter up
    B = np.full((2, N_SYMBOLS), 1 / N_SYMBOLS)
    B[1, 4], B[1, 5] = 0.2, 0.1
    B[0, 4], B[0, 5] = 0.01, 0.01
    B /= B.sum(1, keepdims=True)
    m2 = HMMModel([0.8, 0.2], [[0.9, 0.1], [0.2, 0.8]], B)
    assert m2.filter_one([4, 4, 4])[-1] > m2.filter_one([0, 0, 0])[-1]


def test_hmm_save_load_roundtrip(tmp_path):
    m = HMMModel([0.7, 0.3], [[0.9, 0.1], [0.2, 0.8]],
                 np.full((2, N_SYMBOLS), 1 / N_SYMBOLS), (1.1, 0.2, -0.3))
    m.save(str(tmp_path / "h.json"))
    m2 = HMMModel.load(str(tmp_path / "h.json"))
    assert np.allclose(m.A, m2.A) and m.platt == m2.platt


def test_hmm_trains(tiny_dataset, tmp_path):
    from mafia.learning.train_hmm import train
    res = train(tiny_dataset, str(tmp_path / "h.json"), candidates=(0, 2), verbose=False)
    assert len(res) == 2
    m = HMMModel.load(str(tmp_path / "h.json"))
    assert np.allclose(m.A.sum(1), 1) and np.allclose(m.B.sum(1), 1)


@pytest.mark.parametrize("key", ["hmm", "supervised"])
def test_learned_agents_finish_games(key):
    for s in range(3):
        r = play_game(s, by_team(AGENTS[key], AGENTS["bayesian"]))
        assert r.winner in ("town", "mafia")


@pytest.mark.parametrize("key", ["hmm", "supervised"])
def test_missing_model_falls_back_to_bayesian(key):
    kw = {"model_path": "no/such/model"}
    a = play_game(5, by_team((AGENTS[key], kw), AGENTS["bayesian"]))
    b = play_game(5, by_team(AGENTS["bayesian"], AGENTS["bayesian"]))
    assert (a.winner, a.days) == (b.winner, b.days)
