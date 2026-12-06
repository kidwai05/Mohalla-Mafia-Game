"""Entry point. Running with no command starts the terminal game.

    python main.py cli [--seed N] [--role villager|mafia|doctor|detective] [--name NAME]
    python main.py tournament [--games 400] [--full] [--brains random,bayesian,csp]
    python main.py solvers [--positions 100] [--scaling] [--max-n 13] [--csv FILE]
    python main.py serve [--port 5000] [--db URL]   web UI at http://127.0.0.1:5000
    python main.py evolve [--generations 30] [--pop 20] [--games 100]
    python main.py cluster [--k 3]
    python main.py qtrain [--games 20000]
    python main.py simulate     (self-play dataset: --games N --out FILE)
"""
import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="main.py", description="Mohalla Mafia")
    sub = ap.add_subparsers(dest="cmd")   # no command = play in the terminal

    c = sub.add_parser("cli", help="play in the terminal")
    c.add_argument("--seed", type=int)
    c.add_argument("--role", choices=["villager", "mafia", "doctor", "detective"])
    c.add_argument("--name", default="You")

    t = sub.add_parser("tournament", help="seeded batch with win rates and 95%% CIs")
    t.add_argument("--games", type=int, default=400)
    t.add_argument("--full", action="store_true", help="also compare Mafia brains")
    t.add_argument("--brains", default="random,heuristic,bayesian,montecarlo,csp",
                   help="comma-separated: random,heuristic,bayesian,montecarlo,csp")

    v = sub.add_parser("solvers", help="DFS / BFS / A* / CSP nodes-expanded comparison")
    v.add_argument("--positions", type=int, default=100)
    v.add_argument("--scaling", action="store_true", help="nodes vs number of seats")
    v.add_argument("--max-n", type=int, default=13)
    v.add_argument("--csv", help="write the scaling table to this CSV file")

    w = sub.add_parser("serve", help="run the web UI")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=5000)
    w.add_argument("--debug", action="store_true")
    w.add_argument("--db", help="keep games in a database (sqlite:///data/games.sqlite or a "
                                "postgres:// URL; default: DATABASE_URL, else memory)")
    e = sub.add_parser("evolve", help="genetic algorithm: tune AgentParams")
    e.add_argument("--generations", type=int, default=30)
    e.add_argument("--pop", type=int, default=20)
    e.add_argument("--games", type=int, default=100, help="games per fitness evaluation")
    e.add_argument("--workers", type=int, default=0, help="0 = all CPU cores")
    e.add_argument("--seed", type=int, default=0)

    q = sub.add_parser("qtrain", help="Q-learning self-play training (Rookie)")
    q.add_argument("--games", type=int, default=20000)

    kc = sub.add_parser("cluster", help="k-means play-style clusters")
    kc.add_argument("--k", type=int, default=3)

    d = sub.add_parser("simulate", help="generate the self-play dataset")
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--start-seed", type=int, default=10000)
    d.add_argument("--out", default="data/selfplay.npz")

    a = ap.parse_args()
    if a.cmd is None:
        a.cmd, a.seed, a.role, a.name = "cli", None, None, "You"
    if a.cmd == "cli":
        from mafia.ui.cli import play_cli
        play_cli(a.seed, a.role, a.name)
    elif a.cmd == "tournament":
        from mafia.tournament import main as run
        run(a.games, a.full, [b.strip() for b in a.brains.split(",")])
    elif a.cmd == "serve":
        from mafia.ui.server import serve
        serve(a.host, a.port, a.debug, a.db)
    elif a.cmd == "solvers":
        from mafia.solvers.benchmark import (WorldProblem, collect_positions,
                                             compare_solvers, format_rows,
                                             format_scaling, scaling_csv,
                                             scaling_experiment)
        probs = [WorldProblem.from_observation(o) for o in collect_positions(a.positions)]
        print(f"Most likely world on {len(probs)} mid-game positions "
              f"(9 seats, varied viewpoints)\n")
        print(format_rows(compare_solvers(probs)))
        print("\nnodes = nodes visited; peak = most nodes held in memory at once.")
        print("enumerate scores all 1,512 worlds with numpy (the reference answer).")
        if a.scaling:
            print(f"\nMean nodes visited, Day-1 positions, 3 per table size\n")
            rows = scaling_experiment(range(5, a.max_n + 1))
            print(format_scaling(rows))
            if a.csv:
                scaling_csv(rows, a.csv)
                print(f"\nwritten to {a.csv}")
    elif a.cmd == "evolve":
        from mafia.learning.genetic import compare_on_test, plot_history, run_ga
        run_ga(a.generations, a.pop, a.games, a.seed, a.workers)
        print("chart:", plot_history())
        print("\n" + compare_on_test(500))
    elif a.cmd == "qtrain":
        from mafia.learning import qtrainer
        qtrainer.train(a.games)
        print("chart:", qtrainer.plot_curve())
        print("\n" + qtrainer.policy_summary())
        print("\n" + qtrainer.compare_on_test(500))
    elif a.cmd == "cluster":
        from mafia.learning.cluster import format_result, plot_clusters, run_cluster
        r = run_cluster(k=a.k)
        print(format_result(r))
        print("chart:", plot_clusters(r))
    elif a.cmd == "simulate":
        from mafia.learning.simulate import generate_dataset
        path = generate_dataset(a.games, a.start_seed, a.out,
                                progress=lambda m: print(m, flush=True))
        print(f"dataset written to {path}")
    else:
        print(f"'{a.cmd}' is not implemented yet (see the milestone plan).")


if __name__ == "__main__":
    main()
