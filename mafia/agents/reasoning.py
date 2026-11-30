"""Evidence ledger and "Because" reasons.

Owner: Fatema   Milestone: M1

facts() turns the public record into concrete, checkable statements about one
player, each with a weight (positive = suspicious, negative = innocent). Every
accusation the AI makes is explained with these, so the reasons are real.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from ..belief.belief_model import Posterior
from ..core.config import DETECTIVE, MAFIA
from ..core.events import Event, Observation


@dataclass(frozen=True)
class Fact:
    w: float
    text: str


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def first_sentence(s: str) -> str:
    m = re.match(r"^.*?[.!?](\s|$)", s)
    return m.group(0).strip() if m else s


def death_of(obs: Observation, seat: int) -> Optional[Event]:
    for e in obs.log:
        if e.kind == "death" and e.target == seat:
            return e if e.role >= 0 else None
    return None


def heat_of(obs: Observation, b: int) -> int:
    """How many different living players named b today."""
    return len({e.actor for e in obs.log
                if e.kind == "accuse" and e.target == b and e.day == obs.day
                and obs.alive[e.actor]})


def facts(obs: Observation, b: int, post: Optional[Posterior] = None
          ) -> list[Fact]:
    n = obs.names
    out: list[Fact] = []
    town = lambda r: r != MAFIA          # noqa: E731

    for e in obs.log:
        if e.kind == "vote" and e.actor == b:
            d = death_of(obs, e.target)
            if d and d.how == "vote" and d.day == e.day:
                out.append(
                    Fact(3.4, f"{n[b]} voted to eliminate {n[e.target]} on day "
                              f"{e.day}, and {n[e.target]} turned out to be Town")
                    if town(d.role) else
                    Fact(-3.2, f"{n[b]} voted against {n[e.target]} on day "
                               f"{e.day}, and {n[e.target]} was Mafia"))
        elif e.kind == "accuse" and e.actor == b:
            d = death_of(obs, e.target)
            if d:
                out.append(
                    Fact(2.6, f"{n[b]} accused {n[e.target]}, who is now "
                              f"confirmed Town")
                    if town(d.role) else
                    Fact(-2.8, f"{n[b]} accused {n[e.target]}, who was Mafia"))
        elif e.kind == "defend" and e.actor == b and e.target != b:
            d = death_of(obs, e.target)
            if d and not town(d.role):
                out.append(Fact(3, f"{n[b]} defended {n[e.target]}, who was Mafia"))
        elif e.kind == "claim" and e.actor == b:
            d = death_of(obs, e.target)
            if d and ((e.verdict == "mafia") == town(d.role)):
                out.append(Fact(
                    8, f"{n[b]} claimed {n[e.target]} was "
                       f"{'Mafia' if e.verdict == 'mafia' else 'innocent'}, but "
                       f"{n[e.target]}'s card says "
                       f"{'Town' if town(d.role) else 'Mafia'}"))
        elif e.kind == "night" and b in e.accused:
            out.append(Fact(2.6, f"{n[e.target]} had accused {n[b]} and was "
                                 f"killed that same night"))
        elif (e.kind == "claim" and e.target == b and e.actor != b
              and obs.alive[e.actor]):
            c = (0.7 if post is None
                 else max(0.35, min(1.0, float(post.detective[e.actor]) * 1.2)))
            if e.verdict == "mafia":
                out.append(Fact(4 * c, f"{n[e.actor]} says they are the Detective "
                                       f"and checked {n[b]}: Mafia"))
            else:
                out.append(Fact(-4 * c, f"{n[e.actor]} says they are the Detective "
                                        f"and cleared {n[b]}"))

    claimers = {e.actor for e in obs.log if e.kind == "claim"}
    if len(claimers) >= 2 and b in claimers:
        out.append(Fact(1.6, f"two people claim to be the Detective, and "
                             f"{n[b]} is one of them"))
    heat = heat_of(obs, b)
    if heat >= 2:
        out.append(Fact(0.7 * heat, f"{heat} players have already named {n[b]} today"))
    if any(e.kind == "pass" and e.actor == b for e in obs.log):
        out.append(Fact(0.9, f"{n[b]} keeps passing instead of committing to a read"))
    if obs.role == DETECTIVE:
        for r in obs.probes:
            if r.target == b:
                out.append(Fact(12 if r.mafia else -6,
                                f"my own investigation on night {r.night} showed "
                                f"{n[b]} is {'Mafia' if r.mafia else 'not Mafia'}"))

    seen: set[str] = set()
    uniq = [f for f in out if not (f.text in seen or seen.add(f.text))]
    return sorted(uniq, key=lambda f: -f.w)


def why_accuse(rng, obs: Observation, me: int, b: int, B: Posterior,
               ctx: str = "") -> str:
    n = obs.names
    fs = [f for f in facts(obs, b, B) if f.w >= 0.7]
    pct = round(float(B.mafia[b]) * 100)
    if fs:
        t = cap(fs[0].text) + "."
        if len(fs) > 1:
            t += " " + rng.choice(["On top of that, ", "Also, ", "And "]) + fs[1].text + "."
        elif fs[0].w < 1.5 and obs.role != MAFIA:
            t += (f" Weighing everything else I have seen, that puts them at "
                  f"about {pct}% for me.")
        elif fs[0].w < 1.5:
            t += " I have not heard a convincing answer to that yet."
        return t
    if (obs.day == 1 and ctx != "reply"
            and not any(e.kind == "accuse" and e.target == b for e in obs.log)):
        return (f"Day 1 and nobody has shown anything yet. I would rather start "
                f"the conversation with {n[b]} than sit on my hands. How they "
                f"answer will tell us something.")
    if obs.role == MAFIA:
        return rng.choice([
            f"{n[b]} has been careful not to say anything that can be checked, "
            f"and I do not trust that.",
            f"{n[b]} keeps following the room instead of leading it. That is "
            f"what I would do if I were hiding.",
            f"The way the votes bend around {n[b]} does not sit right with me."])
    if pct < 35:
        return (f"Nobody stands out yet. If I have to pick, {n[b]} is marginally "
                f"ahead in my numbers at {pct}%, so I am testing that read.")
    return (f"I cannot point to one hard fact, but weighing every accusation and "
            f"vote so far, {n[b]} is my top suspect at about {pct}%.")


def reasons_for(obs: Observation, me: int, b: int, kind: str,
                post: Optional[Posterior] = None) -> list[str]:
    """Ready-made reasons a human player can attach to an accusation / defence."""
    n = obs.names
    fs = facts(obs, b, post)
    out: list[str] = []
    if kind == "accuse":
        out += [cap(f.text) + "." for f in [f for f in fs if f.w >= 0.7][:3]]
        if obs.day == 1 and not out:
            out.append(f"Day 1 and no evidence yet. I want to hear how {n[b]} answers.")
        out.append(f"Gut feeling: something about {n[b]} feels off.")
    else:
        out += [cap(f.text) + "." for f in [f for f in fs if f.w <= -1.5][:3]]
        if b == me:
            out += ["I'm Town. Judge me by how I vote.",
                    "I'm only trying to help us find the Mafia."]
        else:
            out += [f"I think {n[b]} is Town.",
                    f"Piling on {n[b]} without evidence helps the Mafia."]
    return out


# ----------------------------------------------------- night "Because" lines
def kill_why(obs: Observation, B: Posterior, team: set, t: int) -> str:
    n = obs.names
    pointed = sum(1 for e in obs.log if e.kind == "accuse" and e.actor == t
                  and e.target in team)
    if pointed:
        return f"{n[t]} has been pointing at us."
    if B.detective[t] > 0.3:
        return (f"{n[t]} reads like the Detective ({round(float(B.detective[t]) * 100)}%). "
                f"Every night they live is a night they can expose us.")
    if B.doctor[t] > 0.3:
        return f"{n[t]} could be the Doctor. Remove them and nobody is saving anyone."
    return f"{n[t]} is trusted and loud. Without them the town\u2019s vote gets weaker."


def guard_why(obs: Observation, B: Posterior, me: int, t: int) -> str:
    n = obs.names
    if t == me:
        return "The Mafia would love to remove the Doctor. I will stay in tonight."
    return (f"{n[t]} is trusted at the table ({round(float(B.detective[t]) * 100)}% "
            f"Detective in my numbers) and the Mafia will want them quiet.")


def probe_why(obs: Observation, B: Posterior, t: int) -> str:
    return (f"{obs.names[t]} is the biggest open question in my numbers: "
            f"{round(float(B.mafia[t]) * 100)}% Mafia and nothing to confirm it.")
