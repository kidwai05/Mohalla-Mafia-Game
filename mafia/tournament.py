"""Seeded tournaments with Wilson 95% confidence intervals.

Owner: Fatema   Milestone: M1

Every brain plays exactly the same deals (seeds 0..N-1 by default), so
differences between brains come from the brains, not from lucky seeds.
Training data must use seeds >= TRAIN_SEED_START so train and test never overlap.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Sequence

from .agents import AGENTS, BayesianAgent
from .core.config import GameConfig
from .learning.simulate import by_team, play_game

TEST_SEEDS = range(0, 500)
TRAIN_SEED_START = 10_000


def wilson_interval(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion. Sensible even at 0 or n wins."""
    if n == 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lo = 0.0 if wins == 0 else max(0.0, centre - half)
    hi = 1.0 if wins == n else min(1.0, centre + half)   # avoid 0.9999999999999999
    return lo, hi


@dataclass(frozen=True)
class Matchup:
    label: str
    games: int
    town_wins: int
    avg_days: float
    seconds: float

    @property
    def rate(self) -> float:
        return self.town_wins / self.games

    @property
    def ci(self) -> tuple[float, float]:
        return wilson_interval(self.town_wins, self.games)


def run_matchup(label: str, town, mafia, seeds: Iterable[int] = TEST_SEEDS,
                config: Optional[GameConfig] = None) -> Matchup:
    seeds = list(seeds)
    t0 = time.time()
    wins = days = 0
    assign = by_team(town, mafia)
    for s in seeds:
        r = play_game(s, assign, config)
        wins += r.winner == "town"
        days += r.days
    return Matchup(label, len(seeds), wins, days / len(seeds), time.time() - t0)


def town_brain_table(brains: Sequence[str] = ("random", "heuristic", "bayesian",
                                              "montecarlo"),
                     mafia: str = "bayesian", games: int = 400,
                     progress: Optional[Callable[[str], None]] = None
                     ) -> list[Matchup]:
    """Each brain plays Town against the same fixed Mafia."""
    out = []
    for b in brains:
        if progress:
            progress(f"  playing {b} Town ...")
        out.append(run_matchup(b, AGENTS[b], AGENTS[mafia], range(games)))
    return out


def mafia_brain_table(brains: Sequence[str] = ("random", "heuristic", "bayesian"),
                      town: str = "bayesian", games: int = 400,
                      progress: Optional[Callable[[str], None]] = None
                      ) -> list[Matchup]:
    """Each brain plays Mafia against the same fixed Town (lower = better Mafia)."""
    out = []
    for b in brains:
        if progress:
            progress(f"  playing {b} Mafia ...")
        out.append(run_matchup(b, AGENTS[town], AGENTS[b], range(games)))
    return out


def format_table(title: str, rows: Sequence[Matchup], side: str = "Town") -> str:
    head = (f"{title}\n{'brain':<12}{'games':>6}{side + ' wins':>12}"
            f"{'win rate':>10}   {'95% CI (Wilson)':<18}{'avg days':>9}")
    lines = [head, "-" * len(head.splitlines()[-1])]
    for m in rows:
        lo, hi = m.ci
        lines.append(f"{m.label:<12}{m.games:>6}{m.town_wins:>12}{m.rate:>10.1%}"
                     f"   [{lo:>5.1%}, {hi:>5.1%}]    {m.avg_days:>6.2f}")
    return "\n".join(lines)


DEFAULT_BRAINS = ("random", "heuristic", "bayesian", "montecarlo", "csp")


def main(games: int = 400, full: bool = False,
         brains: Sequence[str] = DEFAULT_BRAINS) -> None:
    say = lambda s: print(s, flush=True)    # noqa: E731
    say(f"Seeds 0-{games - 1}, identical for every brain. 9 seats, roles hidden.\n")
    rows = town_brain_table(brains=brains, games=games, progress=say)
    say("\n" + format_table("Town brain vs a fixed Bayesian Mafia", rows))
    if full:
        rows = mafia_brain_table(brains=[b for b in brains if b != "montecarlo"],
                                 games=games, progress=say)
        say("\n" + format_table("Mafia brain vs a fixed Bayesian Town "
                                "(lower Town rate = stronger Mafia)", rows))
