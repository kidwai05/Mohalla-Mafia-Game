"""All-AI game runner (self-play).

Owner: Both   Milestone: M1 (runner) / M3 (dataset writer, Rida)

play_game() runs one seeded all-AI game and returns a GameResult. `day_hook`
is called at the end of every day with (game, agents): Rida's FeatureExtractor
plugs in there to log player-day rows without touching the game loop.
"""
from __future__ import annotations

from typing import Callable, Optional

from ..core.config import MAFIA, GameConfig
from ..core.game import GameResult
from ..director import Assign, Director


def by_team(town, mafia) -> Assign:
    """Assignment: one brain for all Town seats, another for all Mafia seats.
    Each argument is a class or a (class, kwargs) tuple."""
    return lambda seat, role: mafia if role == MAFIA else town


def play_game(seed: int, assign: Assign, config: Optional[GameConfig] = None,
              day_hook: Optional[Callable] = None) -> GameResult:
    return Director.create(seed, human=False, assign=assign, config=config,
                           day_hook=day_hook).run_to_end()


# ---------------------------------------------------------------- M3: dataset
# (Rida) Self-play dataset writer. Every game is an all-Bayesian table played on
# a training seed (>= TRAIN_SEED_START), so it never overlaps the test seeds 0-499.
def _dataset_chunk(args):
    start, stop = args
    import numpy as np
    from ..agents import AGENTS
    from .features import DatasetLogger
    B = AGENTS["bayesian"]
    out = []
    for s in range(start, stop):
        log = DatasetLogger(s)
        play_game(s, by_team(B, B), day_hook=log)
        out.append(log.array())
    return np.vstack(out)


def generate_dataset(n_games: int = 20_000, start_seed: int = 10_000,
                     path: str = "data/selfplay.npz", workers: int = 0,
                     progress: Optional[Callable[[str], None]] = None) -> str:
    """Play n_games self-play games and save player-day rows to `path`.

    The .npz holds X (rows x columns), `columns` (names), `seed` per row.
    workers=0 uses every CPU core.
    """
    import os
    from concurrent.futures import ProcessPoolExecutor

    import numpy as np
    from .features import COLUMNS

    workers = workers or os.cpu_count() or 1
    step = max(50, n_games // (workers * 8))
    chunks = [(s, min(s + step, start_seed + n_games))
              for s in range(start_seed, start_seed + n_games, step)]
    parts = []
    with ProcessPoolExecutor(workers) as pool:
        for i, part in enumerate(pool.map(_dataset_chunk, chunks), 1):
            parts.append(part)
            if progress:
                progress(f"  {i}/{len(chunks)} chunks")
    X = np.vstack(parts)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    np.savez_compressed(path, X=X, columns=np.array(COLUMNS))
    return path
