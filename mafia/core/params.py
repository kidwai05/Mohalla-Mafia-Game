"""AgentParams: every tunable number in one place.

Owner: Fatema (M1) -> Rida tunes these with the genetic algorithm (M4).

Defaults are the hand-set values from the prototype. Likelihood fields are
named  <behaviour>_<actor team>_<target team>  where "maf" = Mafia, "town" =
anyone else.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace


@dataclass(frozen=True)
class AgentParams:
    # P(accuse) by (accuser, target)
    acc_maf_maf: float = 0.03
    acc_maf_town: float = 0.20
    acc_town_maf: float = 0.19
    acc_town_town: float = 0.14
    # P(vote)
    vote_maf_maf: float = 0.07
    vote_maf_town: float = 0.20
    vote_town_maf: float = 0.26
    vote_town_town: float = 0.14
    # P(defend)
    def_maf_maf: float = 0.14
    def_maf_town: float = 0.07
    def_town_maf: float = 0.04
    def_town_town: float = 0.14
    # Detective claims: P(make a claim) by claimer's true role
    claim_det: float = 0.75
    claim_maf: float = 0.12
    claim_other: float = 0.015
    # ...and P(verdict | claimer, target)
    det_right: float = 0.9
    det_wrong: float = 0.001
    maf_mafia_on_mafia: float = 0.02
    maf_mafia_on_town: float = 0.5
    maf_innocent_on_mafia: float = 0.35
    maf_innocent_on_town: float = 0.1
    other_verdict: float = 0.1
    # Mafia tends to kill people who accused its members
    night_accuser_boost: float = 1.7
    # behaviour
    gut_bias: float = 0.2       # fixed per-pair "gut feeling" offset
    noise: float = 0.2          # fresh noise added to suspicion each decision
    fake_claim: float = 0.12    # chance a Mafia bluffs a Detective claim

    def with_(self, **kw) -> "AgentParams":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "AgentParams":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})
