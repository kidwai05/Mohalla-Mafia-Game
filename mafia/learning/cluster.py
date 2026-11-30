"""cluster

Owner: Rida   Milestone: M4

k-means on play-style features from the self-play dataset: how a player SPEAKS
and VOTES (not whom others target). Finds groups such as loud accusers,
followers and quiet players, and reports how often each group is really Mafia.

    python main.py cluster [--k 3]

Reading the numbers: Mafia is 20% of seats, so a team "purity" of 0.80 is what a
single cluster of everyone would score. Purity above that, and clusters whose
Mafia rate differs from 20%, mean play style carries information about role.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

DATA_PATH = "data/selfplay.npz"
STYLE = ("acc_rate", "bandwagon_rate", "vote_with_majority", "def_rate",
         "pass_rate", "abstain_rate")


@dataclass
class ClusterResult:
    k: int
    labels: np.ndarray
    names: list
    centers: np.ndarray          # in original units, shape (k, len(STYLE))
    sizes: np.ndarray
    mafia_rate: np.ndarray
    purity: float
    silhouette: float
    coords: np.ndarray           # 2-D PCA of every row
    is_mafia: np.ndarray


def style_matrix(path: str = DATA_PATH, day: int = 2):
    d = np.load(path)
    A, cols = d["X"], list(d["columns"])
    m = A[:, cols.index("day")] == day
    A = A[m]
    c = lambda n: A[:, cols.index(n)]          # noqa: E731
    X = np.stack([c("acc_made_total") / day, c("bandwagon_votes") / day,
                  c("vote_with_majority"), c("def_made") / day,
                  c("passes") / day, c("abstains") / day], axis=1)
    return X, c("is_mafia")


def name_clusters(centers: np.ndarray) -> list:
    """Label clusters by their most distinctive trait, assigned globally so two
    clusters never get the same name (z-scores of the cluster centres)."""
    z = (centers - centers.mean(0)) / (centers.std(0) + 1e-9)
    ix = {s: i for i, s in enumerate(STYLE)}
    traits = {
        "loud accuser": lambda k: z[k, ix["acc_rate"]],
        "follower": lambda k: z[k, ix["bandwagon_rate"]] + z[k, ix["vote_with_majority"]],
        "contrarian": lambda k: -z[k, ix["bandwagon_rate"]] - z[k, ix["vote_with_majority"]],
        "defender": lambda k: z[k, ix["def_rate"]],
        "quiet": lambda k: z[k, ix["pass_rate"]] + z[k, ix["abstain_rate"]]
                           - z[k, ix["acc_rate"]],
    }
    scores = [(fn(k), k, nm) for nm, fn in traits.items() for k in range(len(centers))]
    names, used = [None] * len(centers), set()
    for sc, k, nm in sorted(scores, reverse=True):
        if names[k] is None and nm not in used:
            names[k] = nm
            used.add(nm)
    return [n or f"group {k + 1}" for k, n in enumerate(names)]


def run_cluster(path: str = DATA_PATH, k: int = 3, day: int = 2,
                seed: int = 0) -> ClusterResult:
    X, y = style_matrix(path, day)
    Z = StandardScaler().fit_transform(X)
    km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(Z)
    lab = km.labels_
    sample = np.random.default_rng(seed).choice(len(Z), min(len(Z), 5000), replace=False)
    sil = float(silhouette_score(Z[sample], lab[sample]))
    centers = np.stack([X[lab == j].mean(0) for j in range(k)])
    sizes = np.bincount(lab, minlength=k)
    mrate = np.array([y[lab == j].mean() for j in range(k)])
    purity = float(sum(max(y[lab == j].sum(), (lab == j).sum() - y[lab == j].sum())
                       for j in range(k)) / len(y))
    coords = PCA(n_components=2, random_state=seed).fit_transform(Z)
    return ClusterResult(k, lab, name_clusters(centers), centers, sizes, mrate,
                         purity, sil, coords, y)


def format_result(r: ClusterResult) -> str:
    head = f"{'cluster':<14}{'rows':>8}{'Mafia %':>9}  " + "".join(f"{s:>19}" for s in STYLE)
    lines = [f"k-means, k={r.k}   silhouette {r.silhouette:.3f}   "
             f"purity vs team {r.purity:.3f} (baseline {1 - r.is_mafia.mean():.3f})",
             head, "-" * len(head)]
    for j in range(r.k):
        lines.append(f"{r.names[j]:<14}{r.sizes[j]:>8}{r.mafia_rate[j]:>9.1%}  "
                     + "".join(f"{v:>19.2f}" for v in r.centers[j]))
    return "\n".join(lines)


def plot_clusters(r: ClusterResult, out: str = "charts/kmeans_clusters.png") -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2),
                               gridspec_kw={"width_ratios": [1.5, 1]})
    sub = np.random.default_rng(0).choice(len(r.labels), min(len(r.labels), 6000),
                                          replace=False)
    for j in range(r.k):
        s = sub[r.labels[sub] == j]
        a.scatter(r.coords[s, 0], r.coords[s, 1], s=6, alpha=.35,
                  label=f"{r.names[j]} (n={r.sizes[j]})")
    a.set_title("Play-style clusters (PCA of style features)")
    a.set_xlabel("PC 1"); a.set_ylabel("PC 2"); a.legend(markerscale=3)
    b.bar(r.names, r.mafia_rate * 100)
    b.axhline(r.is_mafia.mean() * 100, color="gray", ls="--", label="overall")
    b.set_ylabel("% of players who are Mafia"); b.set_title("Mafia rate per style")
    b.legend(); plt.setp(b.get_xticklabels(), rotation=15)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.tight_layout(); fig.savefig(out, dpi=150); plt.close(fig)
    return out
