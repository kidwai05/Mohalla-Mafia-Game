"""qtrainer

Owner: Rida   Milestone: M5

QTrainer: self-play Q-learning for the Rookie's day vote.

    python main.py qtrain --games 20000

Every Town seat is a QLearningAgent sharing ONE Q-table; the Mafia is a fixed
Bayesian pair. After each game the table is backed up with reward 1 (Town won) or
0 (Town lost). Exploration is epsilon-greedy, decaying 0.30 -> 0.05.

Seeds: training uses 10,000+, the learning-curve checkpoints use fresh
validation seeds 40,000-40,199, and the final test uses seeds 0-499, so the
numbers in the report never come from games the table learned from.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Optional

import numpy as np

from ..agents.qlearning import ACTIONS, QLearningAgent, QTable
from .simulate import by_team, play_game

TRAIN_SEED_START = 10_000
VALIDATION_SEED_START = 40_000


def _greedy_win_rate(table: QTable, start: int, n: int) -> float:
    from ..agents import AGENTS
    assign = by_team((QLearningAgent, {"table": table, "epsilon": 0.0}),
                     AGENTS["bayesian"])
    return sum(play_game(s, assign).winner == "town"
               for s in range(start, start + n)) / n


def train(games: int = 20_000, eps_start: float = 0.30, eps_end: float = 0.05,
          block: int = 500, eval_every: int = 2_000, eval_games: int = 200,
          out_table: str = "models/qtable.json",
          out_history: str = "data/q_history.json",
          progress: Optional[Callable[[str], None]] = print) -> dict:
    from ..agents import AGENTS
    say = progress or (lambda s: None)
    table = QTable()
    mafia = AGENTS["bayesian"]
    history = {"blocks": [], "checkpoints": [], "games": games}
    history["checkpoints"].append(
        {"game": 0, "greedy_win_rate": _greedy_win_rate(
            table, VALIDATION_SEED_START, eval_games)})
    wins_in_block = 0
    for g in range(games):
        eps = max(eps_end, eps_start - (eps_start - eps_end) * g / (0.8 * games))
        sink: list = []
        assign = by_team((QLearningAgent, {"table": table, "epsilon": eps,
                                           "train": True, "sink": sink}), mafia)
        won = play_game(TRAIN_SEED_START + g, assign).winner == "town"
        table.learn([a.trace for a in sink], won)
        wins_in_block += won
        if (g + 1) % block == 0:
            history["blocks"].append({"game": g + 1, "epsilon": eps,
                                      "train_win_rate": wins_in_block / block})
            wins_in_block = 0
        if (g + 1) % eval_every == 0:
            wr = _greedy_win_rate(table, VALIDATION_SEED_START, eval_games)
            history["checkpoints"].append({"game": g + 1, "greedy_win_rate": wr})
            say(f"  {g + 1:>6}/{games} games  eps {eps:.2f}  "
                f"train {history['blocks'][-1]['train_win_rate']:.1%}  "
                f"greedy (validation) {wr:.1%}  "
                f"states seen {table.visited_states()}/{table.q.shape[0]}")
    table.save(out_table)
    history["states_visited"] = table.visited_states()
    os.makedirs(os.path.dirname(out_history) or ".", exist_ok=True)
    with open(out_history, "w") as f:
        json.dump(history, f, indent=1)
    return history


def policy_summary(table: Optional[QTable] = None, min_visits: int = 200) -> str:
    """How often the learned policy picks each action in well-visited states."""
    t = table or QTable.load()
    seen = t.n.sum(1) >= min_visits
    picks = np.argmax(t.q[seen], axis=1)
    weight = t.n[seen].sum(1)
    lines = [f"Learned policy in {int(seen.sum())} well-visited states "
             f"(>= {min_visits} visits), weighted by visits:"]
    for a, name in enumerate(ACTIONS):
        lines.append(f"  {name:<18}{weight[picks == a].sum() / weight.sum():6.1%}")
    return "\n".join(lines)


def plot_curve(path: str = "data/q_history.json",
               out: str = "charts/q_learning_curve.png") -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with open(path) as f:
        h = json.load(f)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.plot([b["game"] for b in h["blocks"]],
            [b["train_win_rate"] for b in h["blocks"]], alpha=.6,
            label="training games (with exploration), 500-game blocks")
    ax.plot([c["game"] for c in h["checkpoints"]],
            [c["greedy_win_rate"] for c in h["checkpoints"]], "o-", lw=2,
            label="greedy policy on 200 validation games")
    ax.set_xlabel("training games"); ax.set_ylabel("Town win rate")
    ax.set_title("Q-learning learning curve (Rookie)")
    ax.legend(); ax.grid(alpha=.3)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.tight_layout(); fig.savefig(out, dpi=150); plt.close(fig)
    return out


def compare_on_test(games: int = 500) -> str:
    """Before vs after training, seeds 0..games-1, vs a fixed Bayesian Mafia."""
    from ..agents import AGENTS
    from ..tournament import format_table, run_matchup
    maf = AGENTS["bayesian"]
    rows = [
        run_matchup("random votes (eps=1)", (QLearningAgent, {
            "table": QTable(), "epsilon": 1.0}), maf, range(games)),
        run_matchup("before training", (QLearningAgent, {"table": QTable()}),
                    maf, range(games)),
        run_matchup("after training", QLearningAgent, maf, range(games)),
        run_matchup("bayesian (reference)", AGENTS["bayesian"], maf, range(games)),
    ]
    return format_table("Rookie Town vs a fixed Bayesian Mafia", rows)
