"""Tests: Wilson interval, identical seeds across matchups, table output."""
import pytest

from mafia.agents import AGENTS
from mafia.tournament import (Matchup, format_table, run_matchup,
                              town_brain_table, wilson_interval)


def test_wilson_known_values():
    lo, hi = wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    lo, hi = wilson_interval(0, 100)
    assert lo == 0 and 0.03 < hi < 0.05          # stays informative at 0 wins
    lo, hi = wilson_interval(100, 100)
    assert hi == 1 and 0.95 < lo < 0.97
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_wilson_interval_narrows_with_more_games():
    w = lambda n: (lambda lo_hi: lo_hi[1] - lo_hi[0])(wilson_interval(n // 2, n))
    assert w(1000) < w(100) < w(20)


def test_wilson_interval_contains_the_rate():
    for wins in (0, 3, 17, 50, 99, 100):
        lo, hi = wilson_interval(wins, 100)
        assert lo <= wins / 100 <= hi


def test_matchup_is_reproducible_and_seeds_are_shared():
    a = run_matchup("x", AGENTS["random"], AGENTS["bayesian"], range(20))
    b = run_matchup("x", AGENTS["random"], AGENTS["bayesian"], range(20))
    assert (a.games, a.town_wins, a.avg_days) == (b.games, b.town_wins, b.avg_days)


def test_table_runs_and_orders_the_brains_sensibly():
    rows = town_brain_table(brains=("random", "heuristic", "bayesian"), games=60)
    rates = {m.label: m.rate for m in rows}
    assert rates["random"] < rates["heuristic"] < rates["bayesian"]
    text = format_table("t", rows)
    assert "95% CI" in text and "bayesian" in text


def test_matchup_properties():
    m = Matchup("a", 200, 100, 3.0, 1.0)
    assert m.rate == 0.5 and m.ci[0] < 0.5 < m.ci[1]
