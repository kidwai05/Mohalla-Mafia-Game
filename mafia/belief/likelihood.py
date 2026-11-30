"""Behaviour model: P(observed public act | role assignment).

Owner: Fatema   Milestone: M1

Returns a log-likelihood for every world at once (numpy vector). Rules of
thumb encoded here: accusing a Mafia member is evidence of being Town;
defending a player later exposed is evidence of being Mafia; a lone Detective
claim is believed less when a second claimant appears (because a Mafia bluff
is also a possible explanation).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from ..core.params import AgentParams
from ..core.config import DETECTIVE, MAFIA
from ..core.events import Event

EVIDENCE_KINDS = frozenset({"accuse", "vote", "defend", "claim", "night"})


def log_likelihood(ev: Event, worlds: np.ndarray,
                   p: AgentParams) -> Optional[np.ndarray]:
    """Vector of length H, or None if this event carries no evidence."""
    k = ev.kind
    if k in ("accuse", "vote", "defend"):
        a_maf = worlds[:, ev.actor] == MAFIA
        b_maf = worlds[:, ev.target] == MAFIA
        if k == "accuse":
            pr = np.where(a_maf, np.where(b_maf, p.acc_maf_maf, p.acc_maf_town),
                          np.where(b_maf, p.acc_town_maf, p.acc_town_town))
        elif k == "vote":
            pr = np.where(a_maf, np.where(b_maf, p.vote_maf_maf, p.vote_maf_town),
                          np.where(b_maf, p.vote_town_maf, p.vote_town_town))
        else:
            pr = np.where(a_maf, np.where(b_maf, p.def_maf_maf, p.def_maf_town),
                          np.where(b_maf, p.def_town_maf, p.def_town_town))
        return np.log(pr)

    if k == "claim":
        a = worlds[:, ev.actor]
        bm = worlds[:, ev.target] == MAFIA
        says_mafia = ev.verdict == "mafia"
        pc = np.where(a == DETECTIVE, p.claim_det,
                      np.where(a == MAFIA, p.claim_maf, p.claim_other))
        pk_det = np.where(bm == says_mafia, p.det_right, p.det_wrong)
        if says_mafia:
            pk_maf = np.where(bm, p.maf_mafia_on_mafia, p.maf_mafia_on_town)
        else:
            pk_maf = np.where(bm, p.maf_innocent_on_mafia,
                              p.maf_innocent_on_town)
        pk = np.where(a == DETECTIVE, pk_det,
                      np.where(a == MAFIA, pk_maf, p.other_verdict))
        return np.log(pc * pk)

    if k == "night":
        out = np.zeros(len(worlds))
        boost = np.log(p.night_accuser_boost)
        for b in ev.accused:
            out += boost * (worlds[:, b] == MAFIA)
        return out

    return None
