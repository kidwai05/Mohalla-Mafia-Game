"""Position generator and the nodes-expanded comparison.

Owner: Fatema   Milestone: M2

collect_positions()   realistic mid-game Observations from seeded self-play
compare_solvers()     DFS / BFS / A* / CSP on those positions (+ brute force)
scaling_experiment()  the same as the table grows from 5 to 13+ seats
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Optional, Sequence

from ..agents import BayesianAgent, HeuristicAgent
from ..core.config import VILLAGER, GameConfig
from ..core.events import Observation
from ..director import Director
from .problem import WorldProblem, default_mafia
from .world_solver import (SOLVERS, SolveResult, solve_bruteforce)


def collect_positions(count: int = 100, first_seed: int = 0) -> list[Observation]:
    """`count` observations taken at the end of days, from varied seats (Town,
    Mafia, Doctor, Detective), alternating hidden / revealed death roles."""
    out: list[Observation] = []
    seed = first_seed
    while len(out) < count:
        cfg = GameConfig(reveal_roles=bool(seed % 2))
        snap: list[Observation] = []

        def hook(g, agents, snap=snap, seed=seed):
            alive = g.alive_ids()
            snap.append(g.observation(alive[(seed + g.day) % len(alive)]))

        Director.create(seed, assign=lambda s, r: BayesianAgent, config=cfg,
                        day_hook=hook).run_to_end()
        out.extend(snap)
        seed += 1
    return out[:count]


@dataclass
class Row:
    solver: str
    positions: int
    mean_expanded: float
    median_expanded: float
    max_expanded: int
    mean_peak: float
    mean_ms: float
    agree: int                    # positions where it matched the reference


def compare_solvers(problems: Sequence[WorldProblem]) -> list[Row]:
    runs = {name: [] for name in [*SOLVERS, "enumerate"]}
    agree = {name: 0 for name in runs}
    for p in problems:
        ref = solve_bruteforce(p)
        runs["enumerate"].append(ref)
        agree["enumerate"] += 1
        for name, fn in SOLVERS.items():
            r = fn(p)
            runs[name].append(r)
            agree[name] += (r.world == ref.world and r.score == ref.score)
    rows = []
    for name, rs in runs.items():
        ex = [r.expanded for r in rs]
        rows.append(Row(name, len(rs), statistics.mean(ex), statistics.median(ex),
                        max(ex), statistics.mean(r.peak for r in rs),
                        1000 * statistics.mean(r.seconds for r in rs),
                        agree[name]))
    return rows


def format_rows(rows: Sequence[Row]) -> str:
    head = (f"{'solver':<10}{'positions':>10}{'mean nodes':>12}{'median':>9}"
            f"{'max':>9}{'mean peak':>11}{'mean ms':>9}{'= reference':>13}")
    out = [head, "-" * len(head)]
    for r in rows:
        out.append(f"{r.solver:<10}{r.positions:>10}{r.mean_expanded:>12.0f}"
                   f"{r.median_expanded:>9.0f}{r.max_expanded:>9}"
                   f"{r.mean_peak:>11.0f}{r.mean_ms:>9.1f}"
                   f"{r.agree:>10}/{r.positions}")
    return "\n".join(out)


# ------------------------------------------------------------------ scaling
def scaling_problems(n: int, per_n: int, first_seed: int = 0) -> list[WorldProblem]:
    """Day-1 positions for an n-seat table, seen by a Villager."""
    cfg = GameConfig(n=n, n_mafia=default_mafia(n))
    probs: list[WorldProblem] = []
    seed = first_seed
    while len(probs) < per_n:
        snap: list[Observation] = []

        def hook(g, agents, snap=snap):
            if not snap:
                seat = next((s for s in g.alive_ids() if g.roles[s] == VILLAGER), None)
                if seat is not None:
                    snap.append(g.observation(seat))

        Director.create(seed, assign=lambda s, r: HeuristicAgent, config=cfg,
                        day_hook=hook).run_to_end()
        probs += [WorldProblem.from_observation(o) for o in snap]
        seed += 1
    return probs[:per_n]


def scaling_experiment(ns: Sequence[int] = range(5, 14), per_n: int = 3):
    """rows: (n, worlds, {solver: mean nodes expanded})"""
    from ..belief.hypotheses import count_hypotheses
    out = []
    for n in ns:
        probs = scaling_problems(n, per_n)
        means = {}
        for name, fn in SOLVERS.items():
            means[name] = statistics.mean(fn(p).expanded for p in probs)
        out.append((n, count_hypotheses(n, default_mafia(n)), means))
    return out


def format_scaling(rows) -> str:
    names = list(SOLVERS)
    head = f"{'seats':>6}{'worlds':>10}" + "".join(f"{s:>12}" for s in names)
    out = [head, "-" * len(head)]
    for n, worlds, means in rows:
        out.append(f"{n:>6}{worlds:>10}" + "".join(f"{means[s]:>12.0f}" for s in names))
    return "\n".join(out)


def scaling_csv(rows, path: str) -> None:
    names = list(SOLVERS)
    with open(path, "w") as f:
        f.write("seats,worlds," + ",".join(names) + "\n")
        for n, worlds, means in rows:
            f.write(f"{n},{worlds}," + ",".join(f"{means[s]:.1f}" for s in names) + "\n")
