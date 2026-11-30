"""All role assignments ("worlds") for a table.

Owner: Fatema   Milestone: M1

For 9 seats (5 Villagers, 2 Mafia, 1 Doctor, 1 Detective) there are
9!/(5!*2!*1!*1!) = 1,512 of them.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations, permutations
from math import comb

import numpy as np

from ..core.config import DETECTIVE, DOCTOR, MAFIA, VILLAGER


def count_hypotheses(n: int, n_mafia: int) -> int:
    rest = n - n_mafia
    return comb(n, n_mafia) * rest * (rest - 1)


@lru_cache(maxsize=8)
def get_hypotheses(n: int = 9, n_mafia: int = 2) -> np.ndarray:
    """Array of shape (H, n); row k lists every seat's role in world k."""
    blocks = []
    for maf in combinations(range(n), n_mafia):
        rest = [i for i in range(n) if i not in maf]
        pairs = np.array(list(permutations(rest, 2)), dtype=np.int64)
        block = np.full((len(pairs), n), VILLAGER, dtype=np.uint8)
        block[:, list(maf)] = MAFIA
        rows = np.arange(len(pairs))
        block[rows, pairs[:, 0]] = DOCTOR
        block[rows, pairs[:, 1]] = DETECTIVE
        blocks.append(block)
    out = np.concatenate(blocks)
    out.setflags(write=False)
    return out


@lru_cache(maxsize=8)
def indicators(n: int = 9, n_mafia: int = 2):
    """Float 0/1 matrices (H, n) for 'is Mafia', 'is Detective', 'is Doctor'."""
    h = get_hypotheses(n, n_mafia)
    mats = tuple((h == r).astype(np.float64) for r in (MAFIA, DETECTIVE, DOCTOR))
    for m in mats:
        m.setflags(write=False)
    return mats
