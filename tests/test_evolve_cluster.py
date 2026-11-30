"""Milestone 4 (Rida): genetic algorithm, EvolvedAgent, k-means."""
import json

import numpy as np
import pytest

from mafia.agents import AGENTS, EvolvedAgent
from mafia.agents.evolved import load_evolved_params
from mafia.core.params import AgentParams
from mafia.learning import genetic as ga
from mafia.learning.simulate import by_team, generate_dataset, play_game


def test_every_gene_has_sane_bounds_and_default_inside():
    assert set(ga.GENES) == set(AgentParams().to_dict())
    assert (ga.LO < ga.HI).all()
    d = AgentParams().to_dict()
    for g in ga.GENES:
        lo, hi = ga.BOUNDS[g]
        assert lo <= d[g] <= hi, g


def test_vector_roundtrip():
    p = ga.to_params(ga.default_vector())
    assert p.to_dict() == pytest.approx(AgentParams().to_dict())


def test_evolved_agent_registered_and_plays():
    assert AGENTS["evolved"] is EvolvedAgent
    r = play_game(3, by_team(AGENTS["evolved"], AGENTS["bayesian"]))
    assert r.winner in ("town", "mafia")


def test_evolved_without_file_equals_handset(tmp_path):
    kw = {"params_path": str(tmp_path / "missing.json")}
    a = play_game(7, by_team((EvolvedAgent, kw), AGENTS["bayesian"]))
    b = play_game(7, by_team(AGENTS["bayesian"], AGENTS["bayesian"]))
    assert (a.winner, a.days) == (b.winner, b.days)
    assert load_evolved_params(str(tmp_path / "missing.json")) is None


def test_fitness_is_deterministic():
    v = ga.default_vector().tolist()
    assert ga.town_wins((v, 10_000, 8)) == ga.town_wins((v, 10_000, 8))


def test_tiny_ga_runs_and_saves(tmp_path):
    pp, hh = str(tmp_path / "p.json"), str(tmp_path / "h.json")
    res = ga.run_ga(generations=2, pop_size=4, games=6, workers=1, val_games=8,
                    out_params=pp, out_history=hh, progress=None)
    assert len(res["history"]) == 2
    saved = json.load(open(pp))
    p = AgentParams.from_dict(saved["params"])
    d = p.to_dict()
    for g in ga.GENES:                      # every gene stays inside its bounds
        assert ga.BOUNDS[g][0] - 1e-9 <= d[g] <= ga.BOUNDS[g][1] + 1e-9
    assert load_evolved_params(pp) is not None
    assert ga.plot_history(hh, str(tmp_path / "c.png")).endswith("c.png")


def test_ga_is_reproducible(tmp_path):
    out = []
    for i in range(2):
        r = ga.run_ga(2, 4, 5, seed=3, workers=1, val_games=6,
                      out_params=str(tmp_path / f"p{i}.json"),
                      out_history=str(tmp_path / f"h{i}.json"), progress=None)
        out.append(r["history"])
    assert out[0] == out[1]


def test_kmeans_clusters(tmp_path):
    from mafia.learning.cluster import STYLE, format_result, plot_clusters, run_cluster
    p = str(tmp_path / "d.npz")
    generate_dataset(120, 10_000, p, workers=1)
    r = run_cluster(p, k=3)
    assert len(r.names) == 3 and len(set(r.names)) == 3
    assert r.sizes.sum() == len(r.labels) and r.centers.shape == (3, len(STYLE))
    assert 0 < r.purity <= 1 and ((r.mafia_rate >= 0) & (r.mafia_rate <= 1)).all()
    assert "silhouette" in format_result(r)
    assert plot_clusters(r, str(tmp_path / "k.png")).endswith("k.png")
