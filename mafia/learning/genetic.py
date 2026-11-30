"""genetic

Owner: Rida   Milestone: M4

Genetic algorithm that tunes every number in AgentParams (likelihoods, noise,
bluff rate ...). Fitness = Town win rate of an EvolvedAgent Town against a fixed
Bayesian Mafia over `games` seeded games.

    python main.py evolve --generations 30 --pop 20 --games 100

Design notes
* Each generation is scored on its own block of training seeds (>= 10,000), and
  every individual in that generation plays the SAME deals, so differences come
  from the genes, not from luck. The hand-set defaults are scored on the same
  deals every generation so the chart has a fair reference line.
* Because the best score of a noisy 100-game test is optimistic, the best
  candidates are re-scored on a fresh validation block (seeds 40,000+) and the
  winner of THAT is saved. Test seeds 0-499 are never touched during training.
* Operators: tournament selection (k=3), blend crossover, Gaussian mutation,
  2 elites.
"""
from __future__ import annotations

import json
import os
from dataclasses import fields
from typing import Callable, Optional

import numpy as np

from ..core.params import AgentParams

TRAIN_SEED_START = 10_000
VALIDATION_SEED_START = 40_000
GENES = tuple(f.name for f in fields(AgentParams))

# (low, high) per gene; everything not listed is a probability.
_PROB = (0.005, 0.95)
BOUNDS = {name: _PROB for name in GENES}
BOUNDS.update({
    "claim_det": (0.3, 0.99), "claim_other": (0.001, 0.2),
    "det_right": (0.6, 0.99), "det_wrong": (0.0005, 0.1),
    "night_accuser_boost": (1.0, 4.0),
    "gut_bias": (0.0, 0.5), "noise": (0.0, 0.5), "fake_claim": (0.0, 0.5),
})
LO = np.array([BOUNDS[g][0] for g in GENES])
HI = np.array([BOUNDS[g][1] for g in GENES])
SPAN = HI - LO


def to_params(vec: np.ndarray) -> AgentParams:
    return AgentParams.from_dict({g: float(v) for g, v in zip(GENES, vec)})


def default_vector() -> np.ndarray:
    d = AgentParams().to_dict()
    return np.clip(np.array([d[g] for g in GENES]), LO, HI)


def town_wins(args) -> int:
    """Worker: Town wins of an EvolvedAgent with these genes over the seeds."""
    vec, start, n = args
    from ..agents import AGENTS
    from ..agents.evolved import EvolvedAgent
    from .simulate import by_team, play_game
    assign = by_team((EvolvedAgent, {"params": to_params(np.asarray(vec))}),
                     AGENTS["bayesian"])
    return sum(play_game(s, assign).winner == "town"
               for s in range(start, start + n))


def run_ga(generations: int = 30, pop_size: int = 20, games: int = 100,
           seed: int = 0, workers: int = 0, val_games: int = 500,
           out_params: str = "models/ga_params.json",
           out_history: str = "data/ga_history.json",
           progress: Optional[Callable[[str], None]] = print) -> dict:
    from concurrent.futures import ProcessPoolExecutor
    say = progress or (lambda s: None)
    rng = np.random.default_rng(seed)
    workers = workers or os.cpu_count() or 1
    base = default_vector()

    pop = [base.copy()] + [
        np.clip(base + rng.normal(0, 0.12, len(GENES)) * SPAN, LO, HI)
        for _ in range(pop_size - 1)]
    history, pool_best = [], []          # pool_best: (fitness, vector)

    with ProcessPoolExecutor(workers) as ex:
        for g in range(generations):
            start = TRAIN_SEED_START + g * games
            jobs = [(v.tolist(), start, games) for v in pop + [base]]
            wins = list(ex.map(town_wins, jobs))
            fit = np.array(wins[:-1]) / games
            ref = wins[-1] / games                       # hand-set defaults
            order = np.argsort(-fit)
            history.append({"generation": g + 1, "best": float(fit[order[0]]),
                            "mean": float(fit.mean()), "handset": float(ref)})
            pool_best += [(float(fit[i]), pop[i].copy()) for i in order[:4]]
            say(f"  gen {g + 1:>2}/{generations}  best {fit[order[0]]:.1%}  "
                f"mean {fit.mean():.1%}  hand-set {ref:.1%}")

            # next generation
            nxt = [pop[i].copy() for i in order[:2]]     # elites

            def pick():
                idx = rng.choice(len(pop), size=3, replace=False)
                return pop[idx[np.argmax(fit[idx])]]
            while len(nxt) < pop_size:
                a, b = pick(), pick()
                w = rng.uniform(-0.25, 1.25, len(GENES))   # blend crossover
                child = a + w * (b - a)
                mut = rng.random(len(GENES)) < 0.15
                child = child + mut * rng.normal(0, 0.10, len(GENES)) * SPAN
                nxt.append(np.clip(child, LO, HI))
            pop = nxt

        # validation: re-score the best candidates (+ defaults) on fresh deals
        pool_best.sort(key=lambda t: -t[0])
        cands = [base] + [v for _, v in pool_best[:8]]
        val = [w / val_games for w in ex.map(
            town_wins, [(v.tolist(), VALIDATION_SEED_START, val_games)
                        for v in cands])]
    k = int(np.argmax(val))
    best = cands[k]
    say(f"\nvalidation ({val_games} fresh games): hand-set {val[0]:.1%}, "
        f"best candidate {max(val):.1%} -> {'GA candidate' if k else 'hand-set'}"
        f" #{k} saved")
    os.makedirs(os.path.dirname(out_params) or ".", exist_ok=True)
    with open(out_params, "w") as f:
        json.dump({"params": to_params(best).to_dict(),
                   "validation_win_rate": val[k],
                   "handset_validation_win_rate": val[0],
                   "settings": {"generations": generations, "pop": pop_size,
                                "games": games, "seed": seed}}, f, indent=1)
    os.makedirs(os.path.dirname(out_history) or ".", exist_ok=True)
    with open(out_history, "w") as f:
        json.dump(history, f, indent=1)
    return {"history": history, "validation": val, "chosen": k}


def plot_history(path: str = "data/ga_history.json",
                 out: str = "charts/ga_fitness.png") -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with open(path) as f:
        h = json.load(f)
    gens = [r["generation"] for r in h]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(gens, [r["best"] for r in h], label="best of generation", lw=2)
    ax.plot(gens, [r["mean"] for r in h], label="population mean")
    ax.plot(gens, [r["handset"] for r in h], "--", color="gray",
            label="hand-set parameters")
    ax.set_xlabel("generation"); ax.set_ylabel("Town win rate (fitness)")
    ax.set_title("Genetic algorithm: fitness per generation")
    ax.legend(); ax.grid(alpha=.3)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.tight_layout(); fig.savefig(out, dpi=150); plt.close(fig)
    return out


def compare_on_test(games: int = 500) -> str:
    """GA-tuned vs hand-set parameters on test seeds 0..games-1."""
    from ..agents import AGENTS
    from ..agents.evolved import EvolvedAgent, load_evolved_params
    from ..tournament import format_table, run_matchup
    p = load_evolved_params()
    rows = [run_matchup("hand-set", AGENTS["bayesian"], AGENTS["bayesian"],
                        range(games)),
            run_matchup("GA-tuned", (EvolvedAgent, {"params": p}),
                        AGENTS["bayesian"], range(games))]
    return format_table("Town with hand-set vs GA-tuned parameters "
                        "(fixed Bayesian Mafia)", rows)
