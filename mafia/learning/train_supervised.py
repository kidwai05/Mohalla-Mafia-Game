"""train_supervised

Owner: Rida   Milestone: M3

Learns P(player is Mafia | public behaviour features) from the self-play
dataset, then compares it with a majority-class guess and with the exact
Bayesian posterior of a neutral observer.

    python -m mafia.learning.train_supervised

Split is 80/20 BY GAME (all rows of one game stay on one side), so the test
games are unseen. Metrics are reported after day 1 and day 2:
  accuracy  - threshold 0.5 on every player-day row
  log-loss  - how good the probabilities are
  top-1 hit - how often the single most suspicious player really is Mafia
"""
from __future__ import annotations

import os
import pickle
from dataclasses import dataclass

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from .features import COLUMNS, FEATURE_NAMES

MODEL_PATH = "models/classifier.pkl"
DATA_PATH = "data/selfplay.npz"
EPS = 1e-4


@dataclass
class Split:
    X_tr: np.ndarray
    y_tr: np.ndarray
    X_te: np.ndarray
    y_te: np.ndarray
    seed_te: np.ndarray
    day_te: np.ndarray
    bayes_te: np.ndarray
    te_mask: np.ndarray = None      # which dataset rows are test rows


def load_split(path: str = DATA_PATH, test_frac: float = 0.2,
               rng_seed: int = 0) -> Split:
    d = np.load(path)
    A, cols = d["X"], list(d["columns"])
    seeds = A[:, cols.index("seed")]
    uniq = np.unique(seeds)
    rng = np.random.default_rng(rng_seed)
    test_games = set(rng.choice(uniq, size=int(len(uniq) * test_frac),
                                replace=False))
    te = np.array([s in test_games for s in seeds])
    fi = [cols.index(f) for f in FEATURE_NAMES]
    y = A[:, cols.index("is_mafia")]
    return Split(A[~te][:, fi], y[~te], A[te][:, fi], y[te], seeds[te],
                 A[te][:, cols.index("day")], A[te][:, cols.index("bayes_p")], te)


def top1_hit(p: np.ndarray, y: np.ndarray, seed: np.ndarray) -> float:
    """Share of games whose highest-scored player is really Mafia."""
    hits = []
    for s in np.unique(seed):
        m = seed == s
        hits.append(y[m][np.argmax(p[m])] == 1)
    return float(np.mean(hits))


def evaluate(name: str, p: np.ndarray, sp: Split) -> list[dict]:
    rows = []
    for day in (1, 2):
        m = sp.day_te == day
        pp = np.clip(p[m], EPS, 1 - EPS)
        rows.append(dict(model=name, day=day, n=int(m.sum()),
                         accuracy=float(((pp > 0.5) == sp.y_te[m]).mean()),
                         logloss=float(log_loss(sp.y_te[m], pp, labels=[0, 1])),
                         top1=top1_hit(pp, sp.y_te[m], sp.seed_te[m])))
    return rows


def train(path: str = DATA_PATH, out: str = MODEL_PATH, verbose: bool = True):
    sp = load_split(path)
    models = {
        "logistic": make_pipeline(StandardScaler(),
                                  LogisticRegression(max_iter=1000)),
        "tree": DecisionTreeClassifier(max_depth=6, min_samples_leaf=100,
                                       random_state=0),
    }
    for m in models.values():
        m.fit(sp.X_tr, sp.y_tr)
    prior = sp.y_tr.mean()
    results = []
    results += evaluate("majority", np.full(len(sp.y_te), prior), sp)
    results += evaluate("bayes (exact)", sp.bayes_te, sp)
    for name, m in models.items():
        results += evaluate(name, m.predict_proba(sp.X_te)[:, 1], sp)
    # keep the better classifier (lower day-1 + day-2 log-loss)
    score = {n: sum(r["logloss"] for r in results if r["model"] == n)
             for n in models}
    best = min(score, key=score.get)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "wb") as f:
        pickle.dump({"model": models[best], "name": best,
                     "features": FEATURE_NAMES, "prior": float(prior),
                     "all": models}, f)
    if verbose:
        print(f"train rows {len(sp.y_tr):,}  test rows {len(sp.y_te):,}  "
              f"(split by game)  saved best = {best} -> {out}\n")
        print(f"{'model':<15}{'day':>4}{'rows':>8}{'accuracy':>10}"
              f"{'log-loss':>10}{'top-1 hit':>11}")
        for r in results:
            print(f"{r['model']:<15}{r['day']:>4}{r['n']:>8}{r['accuracy']:>10.3f}"
                  f"{r['logloss']:>10.3f}{r['top1']:>11.3f}")
    return results


def load_classifier(path: str = MODEL_PATH):
    with open(path, "rb") as f:
        return pickle.load(f)


if __name__ == "__main__":
    train()
