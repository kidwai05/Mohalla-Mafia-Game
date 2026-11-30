# Mohalla Mafia

A hidden-role game played by competing AI minds. AL-2002 AI Lab, Fall 2026.

## Run

    pip install -r requirements.txt
    python main.py serve                         # play in the browser: http://127.0.0.1:5000
    python main.py cli --role detective          # or play in the terminal
    python main.py tournament --games 400 --full # seeded batch, win rates + 95% CIs
    python main.py solvers --scaling             # DFS/BFS/A*/CSP nodes-expanded tables
    python main.py simulate --games 20000        # self-play dataset -> data/selfplay.npz
    python -m mafia.learning.train_supervised    # models/classifier.pkl + comparison table
    python -m mafia.learning.train_hmm           # models/hmm.json + comparison table
    python main.py evolve                        # GA -> models/ga_params.json, charts/ga_fitness.png
    python main.py qtrain                        # Q-learning -> models/qtable.json, charts/q_learning_curve.png
    python main.py cluster                       # k-means -> charts/kmeans_clusters.png
    python -m pytest                             # 160 tests (5 drive a real browser; they skip without Playwright)

## Status (Milestones 1-2, Fatema's side)

| Layer | Where | State |
|---|---|---|
| Rules | `mafia/core/` | done |
| Belief over 1,512 worlds | `mafia/belief/` | done |
| Random, Heuristic, Bayesian, Monte Carlo agents | `mafia/agents/` | done |
| Step-based Director (pause/resume for a human) | `mafia/director.py` | done |
| Self-play runner, tournament harness | `mafia/learning/simulate.py`, `mafia/tournament.py` | done |
| Terminal game | `mafia/ui/cli.py` | done |
| Web server (JSON API, secrecy filtering) | `mafia/ui/server.py`, `session.py` | done |
| Browser UI wired to the Python engine, reveal screen | `mafia/ui/web/` | done |
| Character roster (which brain sits where) | `mafia/roster.py` | done |
| WorldProblem + DFS / BFS / A* / CSP solvers, CSP proofs | `mafia/solvers/problem.py`, `world_solver.py` | done |
| Expectimax night planner (alpha-beta) | `mafia/solvers/night_planner.py` | done |
| CSP / Search agent ("Logician") | `mafia/agents/csp_agent.py` | done |
| Nodes-expanded benchmark + scaling table | `mafia/solvers/benchmark.py` | done |
| Self-play dataset (20,000 games, 288,868 player-day rows) | `mafia/learning/features.py`, `simulate.py` | done (M3) |
| Supervised classifier (logistic / tree), compared with exact Bayes | `mafia/learning/train_supervised.py`, `agents/supervised.py` | done (M3) |
| HMM (Baum-Welch, forward filtering) + HMM agent | `mafia/agents/hmm.py`, `learning/train_hmm.py` | done (M3) |
| Genetic algorithm + Evolved agent ("Veteran") | `mafia/learning/genetic.py`, `agents/evolved.py` | done (M4) |
| k-means play-style clusters | `mafia/learning/cluster.py` | done (M4) |
| Q-learning agent ("Rookie") + trainer, learning curve | `mafia/agents/qlearning.py`, `learning/qtrainer.py` | done (M5) |

## Adding a brain (Rida)

Subclass `Agent`, give it `name` and `technique`, and register it in
`mafia/agents/__init__.py` under one of the keys the roster knows: `hmm`, `supervised`,
`evolved`, `qlearning`. It then appears in tournaments (`--brains`), at the table in the
browser and on the reveal screen, with no other change. Optional: implement
`beliefs(obs)` (a `Posterior`) and `night_reason(...)` so the "Inside their heads" panel
can show what it believes.

## Conventions

* **Seeds:** test games use seeds 0-499, training games start at 10,000
  (`mafia.tournament.TRAIN_SEED_START`). Every agent gets its own seed derived from
  the game seed, so one brain's choices never disturb another's randomness.
* **Agents see only an `Observation`**, never the `Game`.
* **Tunable numbers** live in `AgentParams` (`mafia/core/params.py`) for the genetic algorithm.
* **Roles hidden on death** is the default (`GameConfig.reveal_roles=False`), matching the
  prototype's "Roles stay secret" mode and the proposal's numbers.
* **Dataset hook:** `Director(day_hook=fn)` calls `fn(game, agents)` at the end of each day.
