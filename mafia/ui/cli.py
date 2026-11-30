"""Terminal mode: play the game against the AI characters.

Owner: Fatema   Milestone: M1

Driven by the same Director as the simulator and the web server.
`input_fn` / `out` are injectable so the game can be played by tests.
"""
from __future__ import annotations

import random
from typing import Callable, Optional

from ..agents.reasoning import reasons_for
from ..core.config import (DETECTIVE, MAFIA, ROLE_NAMES, VILLAGER, DOCTOR)
from ..core.events import (Event, GameOver, Message, ProbeResult, Speech, Vote,
                           VoteResult)
from ..director import Director, Pending

ROLE_BY_NAME = {"villager": VILLAGER, "mafia": MAFIA, "doctor": DOCTOR,
                "detective": DETECTIVE}


def play_cli(seed: Optional[int] = None, role: Optional[str] = None,
             name: str = "You", input_fn: Callable[[str], str] = input,
             out: Callable[[str], None] = print) -> str:
    seed = seed if seed is not None else random.randrange(1 << 30)
    d = Director.create(seed, human=True, human_name=name,
                        human_role=ROLE_BY_NAME.get((role or "").lower()))
    g = d.game
    nm = g.names
    obs = d.observation()
    out(f"\n=== MOHALLA MAFIA  (seed {seed}) ===")
    out(f"You are {name}, seat 0. Your role: {ROLE_NAMES[obs.role].upper()}.")
    if obs.teammates:
        out("Your Mafia partner: " + ", ".join(nm[t] for t in obs.teammates))
    out("At any prompt type ? to see what the AI advisor believes.\n")

    def show(items):
        for it in items:
            if isinstance(it, Message):
                sp = it.speech
                if sp.kind == "abstain":
                    out(f"  {nm[it.seat]} abstains.")
                    continue
                out(f"  {nm[it.seat]}: {sp.text}")
                if sp.why:
                    out(f"      Because: {sp.why}")
            elif isinstance(it, Event):
                if it.kind == "night":
                    out(f"\n  -- Dawn: {nm[it.target]} was killed in the night.")
                elif it.kind == "save":
                    out("\n  -- Dawn: the Doctor saved someone. Nobody died.")
                elif it.kind == "death":
                    r = f" They were the {ROLE_NAMES[it.role]}." if it.role >= 0 else ""
                    if it.how == "vote":
                        out(f"  ** {nm[it.target]} is eliminated.{r}")
                    elif r:
                        out(f"     {r.strip()}")
                elif it.kind == "vote":
                    out(f"  {nm[it.actor]} votes {nm[it.target]}. Because: {it.reason}")
            elif isinstance(it, VoteResult) and it.eliminated is None:
                out("  The vote is tied or empty. Nobody is eliminated.")
            elif isinstance(it, ProbeResult):
                out(f"  [private] Night {it.night}: {nm[it.target]} is "
                    f"{'MAFIA' if it.mafia else 'not Mafia'}.")
            elif isinstance(it, GameOver):
                out(f"\n=== {it.winner.upper()} WINS on day {it.day} ===")
                out("Roles: " + ", ".join(f"{nm[i]}={ROLE_NAMES[r]}"
                                          for i, r in enumerate(g.roles)))

    def ask_int(prompt: str, options, allow_zero: str = "") -> int:
        while True:
            raw = input_fn(prompt).strip()
            if raw == "?":
                advice()
                continue
            if allow_zero and raw == "0":
                return -1
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1]
            out("  Please type one of the numbers shown.")

    def listing(options, extra=""):
        for k, s in enumerate(options, 1):
            out(f"   {k}. {nm[s]}")
        if extra:
            out(f"   0. {extra}")

    def advice():
        B = d.advisor_beliefs()
        if B is None:
            out("  (advisor unavailable)")
            return
        alive = [i for i in g.alive_ids() if i != 0]
        top = sorted(alive, key=lambda i: -B.mafia[i])[:3]
        out("  Advisor: " + "; ".join(f"{nm[i]} {B.mafia[i]:.0%} Mafia" for i in top))

    def decide(p: Pending):
        o = d.observation()
        if p.kind in ("night_kill", "night_protect", "night_probe"):
            verb = {"night_kill": "kill", "night_protect": "protect",
                    "night_probe": "investigate"}[p.kind]
            out(f"\nNight {g.day}: who do you {verb}?")
            listing(p.options)
            return ask_int("> ", p.options)
        if p.kind == "speak":
            out(f"\nYour turn to speak (round {p.round}).")
            menu = [("accuse", "Accuse someone"), ("defend", "Defend someone"),
                    ("pass", "Pass")]
            if o.role in (DETECTIVE, MAFIA):
                menu.insert(2, ("claim", "Claim a Detective result"))
            for k, (_, label) in enumerate(menu, 1):
                out(f"   {k}. {label}")
            kind = menu[ask_int("> ", list(range(len(menu)))) ][0]
            if kind == "pass":
                return Speech("pass", text="I'll pass.")
            out("Who?")
            listing(p.options)
            t = ask_int("> ", p.options)
            if kind == "claim":
                v = ask_int("Verdict: 1. Mafia  2. Innocent\n> ", ["mafia", "innocent"])
                return Speech("claim", t, verdict=v, text=f"I'm the Detective: "
                              f"{nm[t]} is {'Mafia' if v == 'mafia' else 'innocent'}.")
            options = reasons_for(o, 0, t, kind, d.advisor_beliefs())
            out("Pick a reason, or type your own:")
            for k, r in enumerate(options, 1):
                out(f"   {k}. {r}")
            raw = input_fn("> ").strip()
            why = options[int(raw) - 1] if raw.isdigit() and 1 <= int(raw) <= len(options) \
                else (raw or options[-1])
            verb = "I accuse" if kind == "accuse" else "I defend"
            return Speech(kind, t, text=f"{verb} {nm[t]}.", why=why)
        if p.kind == "reply":
            what = "claimed a Detective result on you" if p.challenge == "claim" \
                else "accused you"
            out(f"\n{nm[p.challenger]} {what}. Counter-accuse someone? (0 = no)")
            listing(p.options, "No counter-accusation")
            t = ask_int("> ", p.options, allow_zero="0")
            if t < 0:
                return Speech("reply", p.challenger, text="I deny it.")
            return Speech("reply", p.challenger, text="I deny it, and I have my own suspicion.",
                          counter=(t, f"{nm[t]} looks suspicious to me."))
        if p.kind == "vote":
            out("\nVote now. (0 = abstain)")
            listing(p.options, "Abstain")
            t = ask_int("> ", p.options, allow_zero="0")
            return Vote(t, "My read after listening to everyone.")
        raise ValueError(p.kind)

    step = d.advance()
    while True:
        show(step.items)
        if step.done:
            return step.winner
        step = d.submit(decide(step.pending))
