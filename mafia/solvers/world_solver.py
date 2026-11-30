"""Four ways to find the most likely world, plus a brute-force reference.

Owner: Fatema   Milestone: M2

  solve_dfs    depth-first,  uninformed (explores the whole tree)
  solve_bfs    breadth-first, uninformed (same nodes as DFS, far more memory)
  solve_astar  best-first with an admissible optimistic bound (informed)
  solve_csp    backtracking + forward checking + MRV ordering (constraint search)
  solve_bruteforce  vectorised enumeration of all worlds (the reference)

All return the same world: the highest-scoring one, ties broken by the
lexicographically smallest role tuple. `expanded` counts nodes taken off the
frontier (visited), `peak` the most nodes held in memory at once.

Also: csp_possible_roles / csp_forced_mafia use the CSP to PROVE things from hard
facts (a seat is provably Mafia if no consistent world makes it anything else).
"""
from __future__ import annotations

import heapq
import time
from collections import deque
from dataclasses import dataclass
from typing import Optional

import numpy as np

from ..belief.hypotheses import get_hypotheses
from ..core.config import MAFIA
from .problem import SCALE, WorldProblem


@dataclass
class SolveResult:
    solver: str
    world: Optional[tuple]
    score: Optional[int]
    expanded: int
    generated: int
    peak: int
    seconds: float

    @property
    def log_score(self) -> Optional[float]:
        return None if self.score is None else self.score / SCALE


def _better(score, world, best_score, best_world) -> bool:
    return (best_score is None or score > best_score
            or (score == best_score and world < best_world))


def _roles_of(mask: int):
    return [r for r in range(4) if (mask >> r) & 1]


def _children(p: WorldProblem, assign: tuple, counts: tuple):
    """(role, score gained) for each legal next assignment of seat len(assign)."""
    k = len(assign)
    out = []
    for r in _roles_of(p.domains[k]):
        if counts[r] <= 0:
            continue
        d = p.U[k][r]
        for j in range(k):
            d += p.P[j][k][assign[j]][r]
        out.append((r, d))
    return out


def _sub(counts: tuple, r: int) -> tuple:
    return counts[:r] + (counts[r] - 1,) + counts[r + 1:]


# ------------------------------------------------------------------ DFS / BFS
def solve_dfs(p: WorldProblem) -> SolveResult:
    t0 = time.perf_counter()
    stack = [((), 0, p.counts)]
    best_s = best_w = None
    expanded = generated = 0
    peak = 1
    while stack:
        assign, g, counts = stack.pop()
        expanded += 1
        if len(assign) == p.n:
            if _better(g, assign, best_s, best_w):
                best_s, best_w = g, assign
            continue
        kids = _children(p, assign, counts)
        generated += len(kids)
        for r, d in reversed(kids):             # so the smallest role pops first
            stack.append((assign + (r,), g + d, _sub(counts, r)))
        peak = max(peak, len(stack))
    return SolveResult("DFS", best_w, best_s, expanded, generated, peak,
                       time.perf_counter() - t0)


def solve_bfs(p: WorldProblem) -> SolveResult:
    t0 = time.perf_counter()
    queue = deque([((), 0, p.counts)])
    best_s = best_w = None
    expanded = generated = 0
    peak = 1
    while queue:
        assign, g, counts = queue.popleft()
        expanded += 1
        if len(assign) == p.n:
            if _better(g, assign, best_s, best_w):
                best_s, best_w = g, assign
            continue
        kids = _children(p, assign, counts)
        generated += len(kids)
        for r, d in kids:
            queue.append((assign + (r,), g + d, _sub(counts, r)))
        peak = max(peak, len(queue))
    return SolveResult("BFS", best_w, best_s, expanded, generated, peak,
                       time.perf_counter() - t0)


# ------------------------------------------------------------------------ A*
def _optimistic(p: WorldProblem, assign: tuple, counts: tuple) -> Optional[int]:
    """Upper bound on the score still to be gained, or None if some unassigned
    seat has no role left to take. Admissible and consistent: every term is
    bounded using only roles still available, so it can only shrink as seats
    get assigned."""
    UB, PB, PB2 = p.bounds()
    k, n = len(assign), p.n
    avail = sum(1 << r for r in range(4) if counts[r] > 0)
    masks = []
    for u in range(k, n):
        m = p.domains[u] & avail
        if not m:
            return None
        masks.append(m)
    h = 0
    q = n - k
    for a in range(q):
        u, mu = k + a, masks[a]
        h += UB[u][mu]
        for j in range(k):
            h += PB[j][u][assign[j]][mu]
        for b in range(a + 1, q):
            h += PB2[u][k + b][mu][masks[b]]
    return h


def solve_astar(p: WorldProblem) -> SolveResult:
    """Best-first on f = score so far + optimistic bound on the rest. Heap order
    (-f, assignment) returns the lexicographically smallest optimum on ties."""
    t0 = time.perf_counter()
    h0 = _optimistic(p, (), p.counts)
    expanded = generated = 0
    peak = 1
    best_s = best_w = None
    if h0 is not None:
        heap = [(-h0, (), 0, p.counts)]
        while heap:
            _, assign, g, counts = heapq.heappop(heap)
            expanded += 1
            if len(assign) == p.n:
                best_s, best_w = g, assign
                break
            for r, d in _children(p, assign, counts):
                a2, c2 = assign + (r,), _sub(counts, r)
                h = _optimistic(p, a2, c2)
                if h is None:
                    continue
                generated += 1
                heapq.heappush(heap, (-(g + d + h), a2, g + d, c2))
            peak = max(peak, len(heap))
    return SolveResult("A*", best_w, best_s, expanded, generated, peak,
                       time.perf_counter() - t0)


# ----------------------------------------------------------------------- CSP
def _propagate(dom: list, cnt: list, free: list) -> bool:
    """Forward checking + counting: drop exhausted roles from every free domain,
    fail if a role cannot reach its quota, and force seats when a role has exactly
    as many candidate seats as places left. Mutates dom; returns False on a dead end."""
    changed = True
    while changed:
        changed = False
        avail = sum(1 << r for r in range(4) if cnt[r] > 0)
        for u in free:
            m = dom[u] & avail
            if not m:
                return False
            if m != dom[u]:
                dom[u], changed = m, True
        for r in range(4):
            c = cnt[r]
            if c == 0:
                continue
            holders = [u for u in free if (dom[u] >> r) & 1]
            if len(holders) < c:
                return False
            if len(holders) == c:
                for u in holders:
                    if dom[u] != 1 << r:
                        dom[u], changed = 1 << r, True
    return True


def solve_csp(p: WorldProblem) -> SolveResult:
    t0 = time.perf_counter()
    best = [None, None]
    stats = {"expanded": 0, "generated": 0, "held": 0, "peak": 0}

    def search(dom, cnt, free):
        stats["expanded"] += 1
        if not free:
            world = tuple(d.bit_length() - 1 for d in dom)
            s = p.score(world)
            if _better(s, world, best[0], best[1]):
                best[0], best[1] = s, world
            return
        u = min(free, key=lambda x: (bin(dom[x]).count("1"), x))   # MRV
        roles = _roles_of(dom[u])
        stats["generated"] += len(roles)
        stats["held"] += len(roles)
        stats["peak"] = max(stats["peak"], stats["held"])
        rest = [x for x in free if x != u]
        for r in roles:
            stats["held"] -= 1
            d2, c2 = dom[:], cnt[:]
            d2[u] = 1 << r
            c2[r] -= 1
            if _propagate(d2, c2, rest):
                search(d2, c2, rest)

    dom, cnt, free = list(p.domains), list(p.counts), list(range(p.n))
    stats["peak"] = stats["held"] = 1
    if _propagate(dom, cnt, free):
        search(dom, cnt, free)
    return SolveResult("CSP", best[1], best[0], stats["expanded"],
                       stats["generated"], stats["peak"],
                       time.perf_counter() - t0)


def csp_satisfiable(p: WorldProblem, domains=None) -> bool:
    """Is there ANY world consistent with the hard facts (and `domains`)?"""
    dom, cnt, free = list(domains or p.domains), list(p.counts), list(range(p.n))

    def go(dom, cnt, free):
        if not free:
            return True
        u = min(free, key=lambda x: (bin(dom[x]).count("1"), x))
        rest = [x for x in free if x != u]
        for r in _roles_of(dom[u]):
            d2, c2 = dom[:], cnt[:]
            d2[u] = 1 << r
            c2[r] -= 1
            if _propagate(d2, c2, rest) and go(d2, c2, rest):
                return True
        return False

    return _propagate(dom, cnt, free) and go(dom, cnt, free)


def csp_possible_roles(p: WorldProblem) -> list[set]:
    """For each seat, the roles it can have in at least one consistent world."""
    out = []
    for s in range(p.n):
        ok = set()
        for r in _roles_of(p.domains[s]):
            dom = list(p.domains)
            dom[s] = 1 << r
            if csp_satisfiable(p, dom):
                ok.add(r)
        out.append(ok)
    return out


def csp_forced_mafia(p: WorldProblem) -> list[int]:
    """Seats that are Mafia in EVERY consistent world: logically proven."""
    return [s for s, roles in enumerate(csp_possible_roles(p)) if roles == {MAFIA}]


# --------------------------------------------------------------- brute force
def solve_bruteforce(p: WorldProblem) -> SolveResult:
    t0 = time.perf_counter()
    W = get_hypotheses(p.n, p.counts[1]).astype(np.int64)
    ok = np.ones(len(W), dtype=bool)
    for i, d in enumerate(p.domains):
        ok &= ((d >> W[:, i]) & 1).astype(bool)
    s = np.zeros(len(W), dtype=np.int64)
    for i in range(p.n):
        s += p.unary[i][W[:, i]]
        for j in range(i + 1, p.n):
            if p.pair[i, j].any():
                s += p.pair[i, j][W[:, i], W[:, j]]
    if not ok.any():
        return SolveResult("enumerate", None, None, len(W), 0, len(W),
                           time.perf_counter() - t0)
    s = np.where(ok, s, np.iinfo(np.int64).min)
    top = s.max()
    best = min(tuple(int(x) for x in row) for row in W[s == top])
    return SolveResult("enumerate", best, int(top), len(W), 0, len(W),
                       time.perf_counter() - t0)


SOLVERS = {"DFS": solve_dfs, "BFS": solve_bfs, "A*": solve_astar, "CSP": solve_csp}
