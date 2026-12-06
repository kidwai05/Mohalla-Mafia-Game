"""Human-game dataset -> comparison -> the 'Apprentice' brain."""
import os
import random

import numpy as np
import pytest

from mafia.agents import AGENTS
from mafia.agents.supervised_human import SupervisedHumanAgent
from mafia.learning.collect import collect
from mafia.learning.features import COLUMNS
from mafia.learning.simulate import by_team, play_game
from mafia.learning.train_human import compare, save_model
from mafia.roster import available, lineup, registered
from mafia.ui.server import create_app
from mafia.ui.store import SqlStore

CH = ["penguin", "panda", "pig", "sheep", "frog", "owl", "lion", "cow", "fox"]


def _bot_games(store, n, seed=0):
    rng = random.Random(seed)
    c = create_app(store=store).test_client()

    def move(p):
        k, o = p["kind"], p["options"]
        if k == "continue":
            return {}
        if k.startswith("night"):
            return {"target": rng.choice(o)}
        if k == "speak":
            return {"kind": "pass"}
        if k == "reply":
            return {"text": "no"}
        return {"target": rng.choice(o) if o else -1}

    for i in range(n):
        j = c.post("/api/new", json={"chars": CH, "me": rng.choice(CH),
                                     "consent": True, "player": f"p{i % 4}"}).get_json()
        gid, st = j["setup"]["game_id"], j["step"]
        while not st["over"]:
            st = c.post("/api/action", json={"game_id": gid, **move(st["pending"])}).get_json()


@pytest.fixture(scope="module")
def human_db(tmp_path_factory):
    d = tmp_path_factory.mktemp("h")
    url = f"sqlite:///{d}/games.sqlite"
    _bot_games(SqlStore(url), 16)
    return url, d


def test_collect_matches_the_self_play_layout(human_db):
    url, d = human_db
    info = collect(url, str(d / "h.npz"), "human")
    z = np.load(d / "h.npz")
    assert list(z["columns"]) == list(COLUMNS) and info["rows"] == len(z["X"]) > 0
    assert (z["X"][:, COLUMNS.index("player")] == 0).all()          # human seat only
    allrows = collect(url, str(d / "a.npz"), "all")
    assert allrows["rows"] > info["rows"]
    X = z["X"]
    assert set(np.unique(X[:, COLUMNS.index("is_mafia")])) <= {0.0, 1.0}
    assert (X[:, COLUMNS.index("day")] >= 1).all()


@pytest.mark.skipif(not os.path.exists("data/selfplay.npz"), reason="needs the self-play dataset")
def test_compare_save_and_play_with_the_new_brain(human_db):
    url, d = human_db
    collect(url, str(d / "a.npz"), "all")      # 16 games is too few human-seat rows to have both classes in every fold
    res = compare(str(d / "a.npz"), folds=3, verbose=False)
    assert {r["model"] for r in res} == {"majority", "bayes (exact)", "simulated", "human", "mixed"}
    out = save_model(str(d / "a.npz"), "human", out=str(d / "m.pkl"))
    agent_cls = type("Trained", (SupervisedHumanAgent,), {
        "__init__": lambda self, seat, seed=0, params=None: SupervisedHumanAgent.__init__(
            self, seat, seed, params, model_path=out)})
    r = play_game(3, by_team(agent_cls, agent_cls))
    assert r.winner in ("town", "mafia")


def test_untrained_brain_is_registered_but_not_dealt(monkeypatch, tmp_path):
    assert "supervised_human" in AGENTS and "supervised_human" in registered()
    monkeypatch.setattr(SupervisedHumanAgent, "model_file", str(tmp_path / "nope.pkl"))
    assert "supervised_human" not in available()
    assert "supervised_human" not in lineup(1, 8)
    (tmp_path / "yes.pkl").write_bytes(b"x")
    monkeypatch.setattr(SupervisedHumanAgent, "model_file", str(tmp_path / "yes.pkl"))
    assert "supervised_human" in available() and "supervised_human" in lineup(1, 8)


def test_untrained_brain_still_plays_legal_games():
    for seed in range(5):
        assert play_game(seed, by_team(SupervisedHumanAgent, SupervisedHumanAgent)).days >= 1
