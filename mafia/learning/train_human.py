"""train_human

Supervised learning from HUMAN-played games, compared with the self-play model.

    python -m mafia.learning.collect --db $DATABASE_URL --out data/human.npz
    python -m mafia.learning.train_human --data data/human.npz            # comparison table
    python -m mafia.learning.train_human --data data/human.npz --save     # + models/classifier_human.pkl

Every number is out-of-fold: games are split into k folds BY GAME (a game's rows never
sit on both sides), each model is trained on k-1 folds and scored on the held-out one.
With a few hundred rows a single 80/20 split is too noisy to trust.

Compared on the same human rows:
  majority            always the base rate
  bayes (exact)       the neutral observer's exact posterior
  simulated           models/classifier.pkl, trained only on the 20,000 self-play games
  human               trained only on the other human folds
  mixed               self-play rows plus the other human folds, human rows up-weighted
"""
from __future__ import annotations

import argparse
import os
import pickle

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import FEATURE_NAMES
from .train_supervised import DATA_PATH, MODEL_PATH, Split, evaluate, load_classifier, load_split

HUMAN_MODEL_PATH = "models/classifier_human.pkl"


def load_all(path: str) -> Split:
    """Every row of a dataset as one Split (used as the pool the folds are cut from)."""
    d = np.load(path)
    A, cols = d["X"], list(d["columns"])
    fi = [cols.index(f) for f in FEATURE_NAMES]
    y = A[:, cols.index("is_mafia")]
    return Split(A[:, fi], y, A[:, fi], y, A[:, cols.index("seed")],
                 A[:, cols.index("day")], A[:, cols.index("bayes_p")])


def _model():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


def _fit(X, y, w=None):
    m = _model()
    if w is None:
        m.fit(X, y)
    else:
        m.fit(X, y, logisticregression__sample_weight=w)
    return m


def compare(human_path: str, sim_path: str = DATA_PATH, sim_model: str = MODEL_PATH,
            folds: int = 5, weight: float = 50.0, verbose: bool = True):
    h = load_all(human_path)
    games = np.unique(h.seed_te)
    if len(games) < 2:
        raise SystemExit("need at least 2 human games to cross-validate")
    k = min(folds, len(games))
    sim = load_split(sim_path)
    Xs, ys = sim.X_tr, sim.y_tr
    p_h = np.zeros(len(h.y_te))
    p_m = np.zeros(len(h.y_te))
    for tr, te in GroupKFold(k).split(h.X_te, h.y_te, h.seed_te):
        if len(np.unique(h.y_te[tr])) < 2:
            raise SystemExit("a training fold has only one class; collect more games")
        p_h[te] = _fit(h.X_te[tr], h.y_te[tr]).predict_proba(h.X_te[te])[:, 1]
        Xm = np.vstack([Xs, h.X_te[tr]])
        ym = np.concatenate([ys, h.y_te[tr]])
        wm = np.concatenate([np.ones(len(ys)), np.full(len(tr), weight)])
        p_m[te] = _fit(Xm, ym, wm).predict_proba(h.X_te[te])[:, 1]
    p_s = load_classifier(sim_model)["model"].predict_proba(h.X_te)[:, 1]
    results = []
    results += evaluate("majority", np.full(len(h.y_te), h.y_te.mean()), h)
    results += evaluate("bayes (exact)", h.bayes_te, h)
    results += evaluate("simulated", p_s, h)
    results += evaluate("human", p_h, h)
    results += evaluate("mixed", p_m, h)
    if verbose:
        solo = len(h.y_te) <= 6 * len(games)        # one seat per game: top-1 is meaningless
        print(f"{len(h.y_te):,} human rows from {len(games)} games, {k}-fold CV by game, "
              f"human rows weighted x{weight:g} in 'mixed'\n")
        print(f"{'model':<15}{'day':>4}{'rows':>8}{'accuracy':>10}{'log-loss':>10}{'top-1 hit':>11}")
        for r in results:
            top = "n/a" if solo else f"{r['top1']:.3f}"
            print(f"{r['model']:<15}{r['day']:>4}{r['n']:>8}{r['accuracy']:>10.3f}"
                  f"{r['logloss']:>10.3f}{top:>11}")
        if solo:
            print("\ntop-1 hit needs several players per game; with human-seat rows only it is n/a.")
    return results


def save_model(human_path: str, variant: str = "mixed", sim_path: str = DATA_PATH,
               out: str = HUMAN_MODEL_PATH, weight: float = 50.0) -> str:
    """Fit on ALL human rows (plus self-play rows for 'mixed') and write the model file
    that SupervisedHumanAgent loads. Same pickle layout as models/classifier.pkl."""
    h = load_all(human_path)
    if variant == "human":
        model, X, y = _fit(h.X_te, h.y_te), h.X_te, h.y_te
    else:
        s = load_split(sim_path)
        X = np.vstack([s.X_tr, h.X_te])
        y = np.concatenate([s.y_tr, h.y_te])
        w = np.concatenate([np.ones(len(s.y_tr)), np.full(len(h.y_te), weight)])
        model = _fit(X, y, w)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "wb") as f:
        pickle.dump({"model": model, "name": f"human-{variant}", "features": FEATURE_NAMES,
                     "prior": float(h.y_te.mean()), "all": {variant: model}}, f)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="supervised learning on human-played games")
    ap.add_argument("--data", default="data/human.npz")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--weight", type=float, default=50.0, help="weight of a human row in 'mixed'")
    ap.add_argument("--save", action="store_true", help="also write the model the new brain loads")
    ap.add_argument("--variant", choices=["mixed", "human"], default="mixed",
                    help="which model --save writes")
    ap.add_argument("--out", default=HUMAN_MODEL_PATH)
    a = ap.parse_args()
    compare(a.data, folds=a.folds, weight=a.weight)
    if a.save:
        print("\nsaved", save_model(a.data, a.variant, out=a.out, weight=a.weight))


if __name__ == "__main__":
    main()
