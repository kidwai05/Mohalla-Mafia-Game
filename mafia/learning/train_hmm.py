"""train_hmm

Owner: Rida   Milestone: M3

Fits the HMM (Baum-Welch / EM) on the training games of the self-play dataset,
calibrates it, saves models/hmm.json, and compares it with the other models on
the held-out games (same split as train_supervised).

    python -m mafia.learning.train_hmm
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression

from ..agents.hmm import EPS, HMMModel, K
from .features import N_SYMBOLS
from .train_supervised import DATA_PATH, evaluate, load_split

HMM_PATH = "models/hmm.json"


def sequences(path: str = DATA_PATH):
    """Per (game, player) symbol sequences, in dataset-row order.
    Returns (groups, row_index) where groups[L] = (X (N,L), rows (N,L), labels (N,))."""
    d = np.load(path)
    A, cols = d["X"], list(d["columns"])
    seed, player = A[:, cols.index("seed")], A[:, cols.index("player")]
    day = A[:, cols.index("day")]
    sym = A[:, cols.index("sym")].astype(int)
    y = A[:, cols.index("is_mafia")]
    order = np.lexsort((day, player, seed))
    key = seed[order] * 100 + player[order]
    cuts = np.flatnonzero(np.diff(key)) + 1
    by_len: dict[int, list] = {}
    for idx in np.split(order, cuts):
        by_len.setdefault(len(idx), []).append(idx)
    groups = {}
    for L, lst in by_len.items():
        rows = np.stack(lst)                       # (N, L) dataset row numbers
        groups[L] = (sym[rows], rows, y[rows[:, 0]])
    return groups, A, cols


def _forward_backward(model: HMMModel, X: np.ndarray):
    """Scaled forward-backward for N equal-length sequences. Returns the expected
    counts (start, transitions, emissions) summed over the sequences."""
    N, L = X.shape
    pi, A, B = model.pi, model.A, model.B
    alpha = np.zeros((N, L, K))
    c = np.zeros((N, L))
    a = pi * B[:, X[:, 0]].T
    c[:, 0] = a.sum(1) + EPS
    alpha[:, 0] = a / c[:, [0]]
    for t in range(1, L):
        a = (alpha[:, t - 1] @ A) * B[:, X[:, t]].T
        c[:, t] = a.sum(1) + EPS
        alpha[:, t] = a / c[:, [t]]
    beta = np.ones((N, L, K))
    for t in range(L - 2, -1, -1):
        beta[:, t] = ((B[:, X[:, t + 1]].T * beta[:, t + 1]) @ A.T) / c[:, [t + 1]]
    gamma = alpha * beta
    gamma /= gamma.sum(2, keepdims=True) + EPS
    start = gamma[:, 0].sum(0)
    trans = np.zeros((K, K))
    for t in range(L - 1):
        xi = (alpha[:, t][:, :, None] * A[None]
              * (B[:, X[:, t + 1]].T * beta[:, t + 1])[:, None, :])
        xi /= xi.sum((1, 2), keepdims=True) + EPS
        trans += xi.sum(0)
    emit = np.zeros((K, N_SYMBOLS))
    for t in range(L):
        for k in range(K):
            np.add.at(emit[k], X[:, t], gamma[:, t, k])
    loglik = float(np.log(c).sum())
    return start, trans, emit, loglik


def fit(groups, train_mask_fn, iters: int = 40, verbose: bool = True) -> HMMModel:
    """Baum-Welch started from role-labelled counts (state 1 = Mafia-like)."""
    train = {}
    for L, g in groups.items():
        m = train_mask_fn(g)
        if m.any():
            train[L] = (g[0][m], g[2][m])
    # supervised initialisation: emissions per true team
    emit = np.ones((K, N_SYMBOLS))
    for L, (X, y) in train.items():
        for k in range(K):
            np.add.at(emit[k], X[y == k].ravel(), 1)
    emit /= emit.sum(1, keepdims=True)
    n_m = sum(y.sum() for _, y in train.values())
    n_all = sum(len(y) for _, y in train.values())
    model = HMMModel([1 - n_m / n_all, n_m / n_all],
                     [[0.9, 0.1], [0.1, 0.9]], emit)
    for it in range(iters):
        S, T, E, ll = np.zeros(K), np.zeros((K, K)), np.zeros((K, N_SYMBOLS)), 0.0
        for L, (X, _) in train.items():
            s, t, e, l = _forward_backward(model, X)
            S += s; T += t; E += e; ll += l
        model = HMMModel(S / S.sum(), T / T.sum(1, keepdims=True),
                         (E + 0.5) / (E + 0.5).sum(1, keepdims=True))
        if verbose:
            print(f"  EM iter {it + 1:>2}/{iters}  log-likelihood {ll:,.0f}")
    return model


def _build(groups, A, cols, sp, fit_seeds_mask, iters, verbose=False):
    """Fit the HMM on the rows selected by fit_seeds_mask (per-row bool over the
    dataset), then fit the Platt layer on the same rows. Returns (model, p_all)."""
    seed_col, day_col, y_col = (cols.index(c) for c in ("seed", "day", "is_mafia"))
    keep_seeds = set(np.unique(A[fit_seeds_mask, seed_col]))
    model = fit(groups, lambda g: np.array([A[r[0], seed_col] in keep_seeds
                                            for r in g[1]]), iters, verbose)
    p_state = np.zeros(len(A))
    for L, (X, rows, _) in groups.items():
        p_state[rows] = model.filter_groups(X)
    pc = np.clip(p_state, 1e-6, 1 - 1e-6)
    z = np.log(pc / (1 - pc))
    day, y = A[:, day_col], A[:, y_col]
    lr = LogisticRegression().fit(np.c_[z[fit_seeds_mask], day[fit_seeds_mask]],
                                  y[fit_seeds_mask])
    model.platt = (float(lr.coef_[0][0]), float(lr.coef_[0][1]),
                   float(lr.intercept_[0]))
    return model, lr.predict_proba(np.c_[z, day])[:, 1]


def train(path: str = DATA_PATH, out: str = HMM_PATH,
          candidates=(0, 2, 5, 10, 20, 40), verbose: bool = True):
    """EM can drift away from the 'Town-like / Mafia-like' meaning, so the number
    of EM iterations is chosen on a VALIDATION slice of the training games
    (never on the test games), then the HMM is refit on all training games."""
    from types import SimpleNamespace
    sp = load_split(path)
    groups, A, cols = sequences(path)
    seed_col = cols.index("seed")
    seeds = A[:, seed_col]
    train_seeds = np.unique(seeds[~sp.te_mask])
    val_seeds = set(np.random.default_rng(1).choice(
        train_seeds, size=len(train_seeds) // 10, replace=False))
    is_val = np.array([s in val_seeds for s in seeds])
    fit_rows = ~sp.te_mask & ~is_val
    val = SimpleNamespace(y_te=A[is_val, cols.index("is_mafia")],
                          seed_te=seeds[is_val], day_te=A[is_val, cols.index("day")])
    scores = {}
    for it in candidates:
        _, p = _build(groups, A, cols, sp, fit_rows, it)
        r = evaluate("val", p[is_val], val)
        scores[it] = sum(x["logloss"] for x in r)
        if verbose:
            print(f"  EM iterations {it:>2}: validation log-loss (day1+day2) {scores[it]:.3f}")
    best = min(scores, key=scores.get)
    model, p_all = _build(groups, A, cols, sp, ~sp.te_mask, best)
    model.save(out)
    results = evaluate("hmm", p_all[sp.te_mask], sp)
    if verbose:
        print(f"\nchose {best} EM iterations; refit on all training games, saved {out}"
              f"\n  start P(state)  {np.round(model.pi, 3)}"
              f"\n  transition      {np.round(model.A, 3).tolist()}")
        print(f"\n{'model':<15}{'day':>4}{'accuracy':>10}{'log-loss':>10}{'top-1 hit':>11}")
        for r in results:
            print(f"{r['model']:<15}{r['day']:>4}{r['accuracy']:>10.3f}"
                  f"{r['logloss']:>10.3f}{r['top1']:>11.3f}")
    return results


if __name__ == "__main__":
    train()
