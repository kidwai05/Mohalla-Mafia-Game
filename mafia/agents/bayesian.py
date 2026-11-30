"""BayesianAgent: reasons from a posterior over all role assignments.

Owner: Fatema   Milestone: M1

Port of the prototype's AI policy. Plays every role (Town roles and Mafia) and
attaches a real, evidence-based "Because" line to each accusation and vote.

One deliberate change from the prototype: when choosing a vote, the Mafia used
to get a bonus for the *true* Detective, i.e. it read a secret. It now uses its
own belief that the target is the Detective.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Optional, Sequence

from ..belief.belief_model import BeliefModel, Posterior
from ..core.config import DETECTIVE, DOCTOR, MAFIA
from ..core.events import Event, Observation, ProbeResult, Speech, Vote
from .base import Agent
from .params import AgentParams
from .reasoning import (cap, facts, first_sentence, guard_why, heat_of, kill_why,
                        probe_why, why_accuse)


class BayesianAgent(Agent):
    name = "Bayesian"
    technique = "Bayesian inference over all 1,512 role assignments"

    def __init__(self, seat: int, seed: int = 0,
                 params: Optional[AgentParams] = None) -> None:
        super().__init__(seat, seed, params)
        self.belief: Optional[BeliefModel] = None
        self._announced: set[tuple[int, int]] = set()
        self._gut: dict[tuple[int, int], float] = {}

    # ------------------------------------------------------------ lifecycle
    def reset(self, obs: Observation) -> None:
        super().reset(obs)
        self.belief = BeliefModel(self.seat, obs.role, obs.n, obs.n_mafia,
                                  self.params, obs.teammates)
        self._announced.clear()
        self._gut.clear()

    def observe(self, event: Event) -> None:
        self.belief.observe(event)

    def observe_probe(self, probe: ProbeResult) -> None:
        self.belief.observe_probe(probe.target, probe.mafia)

    def beliefs(self, obs: Observation) -> Posterior:
        return self.belief.posterior()

    def gut(self, j: int) -> float:
        k = (self.seat, j)
        if k not in self._gut:
            self._gut[k] = (self.rng.random() - 0.5) * 2 * self.params.gut_bias
        return self._gut[k]

    # -------------------------------------------------------------- speaking
    def speak(self, obs: Observation, rnd: int) -> Speech:
        rng, me, P = self.rng, self.seat, self.params
        nm = obs.names
        B = self.beliefs(obs)
        others = [j for j in obs.alive_ids if j != me]
        mafia = obs.role == MAFIA
        today_claims = [e for e in obs.log if e.kind == "claim" and e.day == obs.day]

        # Detective: reveal results when it can change the vote
        if obs.role == DETECTIVE:
            sp = self._detective_claim(obs, today_claims)
            if sp:
                return sp

        # Mafia: occasional bluff, defend a partner under pressure
        if mafia:
            fake_done = any(e.kind == "claim" and e.actor in self.team
                            for e in obs.log)
            if (not fake_done and rnd == 1 and not today_claims
                    and rng.random() < P.fake_claim):
                town = [j for j in others if j not in self.team]
                if town:
                    t = sorted(town, key=lambda j: -heat_of(obs, j))[0]
                    return Speech(
                        "claim", t, verdict="mafia",
                        text=f"I'm the Detective. On night {obs.day} I "
                             f"investigated {nm[t]}: they are Mafia.",
                        why="I hid my role to stay alive, but we cannot lose "
                            "more time. Trust the result.")
            pressed = [j for j in others if j in self.team and heat_of(obs, j) >= 2]
            if pressed and rng.random() < 0.45:
                return self._defend(obs, pressed[0], B, partner=True)

        # Town: defend someone who looks innocent but is under pressure
        if not mafia:
            pressed = [j for j in others
                       if heat_of(obs, j) >= 2 and B.mafia[j] < 0.14]
            if pressed and rng.random() < 0.5:
                return self._defend(obs, pressed[0], B, partner=False)

        # occasional pass in the second round
        if rnd == 2 and rng.random() < 0.12:
            return Speech("pass", text=rng.choice(
                ["I'll listen this round.", "Nothing new from me. Keep talking."]),
                why="I'd rather hear more before I add noise.")

        # ---- accuse
        done = list(dict.fromkeys(
            e.target for e in obs.log
            if e.kind == "accuse" and e.actor == me and e.day == obs.day))

        def stand_by(j: int) -> Speech:
            return Speech(
                "stand", j,
                text=rng.choice([f"I stand by what I said about {nm[j]}.",
                                 f"Nothing new from me. My read is still {nm[j]}."]),
                why=f"I already laid out my case against {nm[j]} today, and "
                    f"nothing I have heard changes it.")

        if not others:
            return Speech("pass", text="...", why="No one left to talk about.")

        if mafia:
            town = [j for j in others if j not in self.team and j not in done]
            threat = next((e for e in obs.log
                           if e.kind == "claim" and e.day == obs.day
                           and e.actor != me and obs.alive[e.actor]
                           and e.actor not in self.team
                           and e.target in self.team and e.verdict == "mafia"),
                          None)
            if threat and rng.random() < 0.8:
                target = threat.actor
            else:
                target, bs = -1, -1e9
                for j in town:
                    s = heat_of(obs, j) * 1.0 + rng.random() * 0.7
                    if s > bs:
                        bs, target = s, j
                if target < 0:
                    if done:
                        return stand_by(done[-1])
                    return Speech("pass", text="I have nothing to add.",
                                  why="No new facts from me.")
        else:
            nz = {j: B.mafia[j] + self.gut(j) + (rng.random() - 0.5) * 2 * P.noise
                  for j in others}
            ranked = sorted(others, key=lambda j: -nz[j])
            if ranked[0] in done:
                return stand_by(ranked[0])
            target = ranked[0]
            if (len(ranked) > 1 and ranked[1] not in done
                    and B.mafia[ranked[0]] - B.mafia[ranked[1]] < 0.07
                    and rng.random() < 0.4):
                target = ranked[1]
            if B.mafia[target] < 0.06:
                if done:
                    return stand_by(done[-1])
                return Speech(
                    "pass", text=rng.choice(
                        ["Nobody left looks guilty to me right now.",
                         "I have nothing solid, so I will not invent something."]),
                    why="Everyone I could name is below 6% in my numbers, and a "
                        "baseless accusation only helps the Mafia.")
            hard = [f for f in facts(obs, target, B)
                    if f.w >= 1.5 and "already named" not in f.text]
            heat = heat_of(obs, target)
            if not hard and heat >= 3 and rng.random() < 0.6:
                return Speech(
                    "pass", text=rng.choice(
                        [f"Everyone is on {nm[target]} and nobody has shown a "
                         f"fact. I'll wait.",
                         f"I'm not joining the pile on {nm[target]} without "
                         f"evidence."]),
                    why=f"{heat} players named {nm[target]} today, but none of "
                        f"them gave anything checkable. A crowd is not a clue, "
                        f"and that is exactly how Town loses a vote.")
            if B.mafia[target] < 0.2 and rnd == 2 and rng.random() < 0.4:
                return Speech("pass", text="Still nothing solid. I'll hold my read.",
                              why="No one is above the rest in my numbers yet, "
                                  "so I will not force an accusation.")

        first = next((e for e in obs.log
                      if e.kind == "accuse" and e.target == target
                      and e.day == obs.day and e.actor != me
                      and obs.alive[e.actor]), None)
        as_claim = mafia and any(e.kind == "claim" and e.day == obs.day
                                 and e.actor == target for e in obs.log)
        why = why_accuse(rng, obs, me, target, B)
        if as_claim:
            why = (f"{nm[target]} says they investigated someone, but nobody can "
                   f"verify it, and the claim shows up exactly when it helps the "
                   f"claimant. Fake until proven otherwise.")
        if first and rnd >= 1 and rng.random() < 0.7:
            text = rng.choice([f"I'm with {nm[first.actor]} on this. {nm[target]}.",
                               f"Same read as {nm[first.actor]}: {nm[target]}."])
        else:
            text = rng.choice([f"I'm pointing at {nm[target]}.",
                               f"My suspect is {nm[target]}.",
                               f"Let's talk about {nm[target]}.",
                               f"{nm[target]}, I have a problem with you."])
        return Speech("accuse", target, text=text, why=why)

    def _detective_claim(self, obs: Observation, today_claims) -> Optional[Speech]:
        me, nm = self.seat, obs.names
        rs = list(obs.probes)
        fresh = [r for r in rs if (r.night, r.target) not in self._announced]
        duel = any(e.actor != me for e in today_claims)
        accused_me = any(e.kind == "accuse" and e.target == me and e.day == obs.day
                         for e in obs.log)
        r = next((x for x in fresh if x.mafia and obs.alive[x.target]), None)
        if r is None and (duel or accused_me):
            r = fresh[-1] if fresh else (rs[-1] if rs else None)
        if (r and obs.alive[r.target]
                and not any(e.actor == me and e.target == r.target
                            for e in today_claims)):
            self._announced.add((r.night, r.target))
            tn = nm[r.target]
            return Speech(
                "claim", r.target, verdict="mafia" if r.mafia else "innocent",
                text=(f"I'm the Detective. On night {r.night} I investigated "
                      f"{tn}: they are Mafia. Vote them out." if r.mafia else
                      f"I'm the Detective. On night {r.night} I checked {tn}: "
                      f"they are not Mafia."),
                why=("Somebody else is claiming my role. One of us is lying, "
                     "and my results are real." if duel else self.rng.choice(
                         ["I stayed quiet because revealing myself puts a target "
                          "on my back, but this is too important to hold.",
                          "I waited until the information could change the vote. "
                          "It can now."])))
        return None

    def _defend(self, obs: Observation, b: int, B: Posterior,
                partner: bool) -> Speech:
        nm = obs.names
        ex = [f for f in facts(obs, b, B) if f.w <= -1.5]
        if ex:
            why = cap(ex[0].text) + "."
        elif partner:
            why = (f"Piling onto {nm[b]} without a single hard fact is how Town "
                   f"loses a vote.")
        else:
            why = (f"By my numbers {nm[b]} is only at {round(float(B.mafia[b]) * 100)}% "
                   f"Mafia, lower than anyone else here.")
        return Speech("defend", b, why=why, text=self.rng.choice(
            [f"Hold on, easy on {nm[b]}.", f"I don't think {nm[b]} is the problem.",
             f"Slow down. {nm[b]} isn't the one."]))

    # -------------------------------------------------------------- replying
    def reply(self, obs: Observation, challenger: int, kind: str) -> Speech:
        rng, me = self.rng, self.seat
        nm = obs.names
        B = self.beliefs(obs)
        mafia = obs.role == MAFIA
        # facts about myself (public record only)
        self_facts = [f for f in facts(obs, me) if f.w <= -1.5]
        others = [j for j in obs.alive_ids if j != me]
        if kind == "claim":
            text = rng.choice([f"That check on me is wrong, {nm[challenger]}.",
                               "A Detective result on me? That's not true."])
            why = (f"If {nm[challenger]} were a real Detective, we would have "
                   f"heard from them before it was convenient." if mafia else
                   f"I know my own role, and {nm[challenger]} is either mistaken "
                   f"or lying. Nothing in my record says Mafia.")
        else:
            text = rng.choice(["Me? Fair question, but no.", "That's reaching.",
                               "Check the record before pointing at me.",
                               "I can answer that."])
            if self_facts:
                why = "Look at my record: " + self_facts[0].text + "."
            elif mafia:
                why = (f"{nm[challenger]} hasn't given a single fact, and it's "
                       f"easy to point at someone quiet.")
            else:
                why = (f"I'm Town. I know that's what everyone says, but "
                       f"{nm[challenger]} has not given a single fact against me.")

        counter = None
        done_c = {e.target for e in obs.log
                  if e.kind == "accuse" and e.actor == me and e.day == obs.day}
        cands = [j for j in others if j not in done_c]
        if cands:
            if mafia:
                town = [j for j in cands if j not in self.team]
                c = (challenger if (challenger not in self.team
                                    and challenger in cands
                                    and rng.random() < 0.6)
                     else rng.choice(town or cands))
            else:
                c = sorted(cands, key=lambda j: -B.mafia[j])[0]
                if kind == "claim" and B.detective[challenger] < 0.6 and challenger in cands:
                    c = challenger
            if c != me and rng.random() < 0.75:
                counter = (c, why_accuse(rng, obs, me, c, B, "reply"))
        return Speech("reply", challenger, text=text, why=why, counter=counter)

    # ---------------------------------------------------------------- voting
    def vote(self, obs: Observation, votes: Sequence[tuple[int, int]]) -> Vote:
        rng, me, P = self.rng, self.seat, self.params
        nm = obs.names
        B = self.beliefs(obs)
        A = obs.alive_ids
        others = [j for j in A if j != me]
        cnt = Counter(t for _, t in votes if t >= 0)
        mafia = obs.role == MAFIA
        best, bs = -1, -1e9
        if mafia:
            for j in others:
                if j in self.team:
                    continue
                s = (cnt[j] * 0.9 + heat_of(obs, j) * 0.5
                     + 0.4 * float(B.detective[j]) + rng.random() * 0.7)
                if s > bs:
                    bs, best = s, j
            for j in others:      # sometimes sacrifice a partner already doomed
                if (j in self.team and cnt[j] >= math.ceil(len(A) / 2) - 1
                        and cnt[j] >= 2 and rng.random() < 0.45):
                    best = j
        else:
            for j in others:
                s = B.mafia[j] + 0.08 * cnt[j] + (rng.random() - 0.5) * 2 * P.noise
                if s > bs:
                    bs, best = s, j
        if best < 0:
            return Vote(-1, "")
        why = why_accuse(rng, obs, me, best, B)
        if mafia and best in self.team:
            why = (f"The vote is already moving against {nm[best]}, and I'd "
                   f"rather be on the right side of it.")
        elif not mafia and cnt[best] >= 1 and rng.random() < 0.4:
            why = (f"{cnt[best]} vote{'s' if cnt[best] > 1 else ''} already on "
                   f"{nm[best]}, which matches my read. " + first_sentence(why))
        return Vote(best, why)

    # ----------------------------------------------------------------- night
    def night_reason(self, obs: Observation, kind: str, target: int) -> str:
        B = self.beliefs(obs)
        if kind == "kill":
            return kill_why(obs, B, self.team, target)
        if kind == "protect":
            return guard_why(obs, B, self.seat, target)
        return probe_why(obs, B, target)

    def night_kill(self, obs: Observation) -> int:
        B = self.beliefs(obs)
        best, bs = -1, -1e9
        for p in obs.alive_ids:
            if p in self.team:
                continue
            acc = sum(1 for e in obs.log if e.kind == "accuse" and e.actor == p
                      and e.target in self.team)
            s = (3 * B.detective[p] + 0.9 * B.doctor[p] + 0.5 * acc
                 + self.rng.random() * 0.8)
            if s > bs:
                bs, best = s, p
        return best

    def night_protect(self, obs: Observation) -> int:
        B = self.beliefs(obs)
        best, bs = -1, -1e9
        for p in obs.alive_ids:
            if p == obs.last_protect:
                continue
            acc = sum(1 for e in obs.log if e.kind == "accuse" and e.actor == p
                      and B.mafia[e.target] > 0.5)
            s = (2.6 * B.detective[p] + 0.5 * acc + (0.45 if p == self.seat else 0)
                 + (1 - B.mafia[p]) * 0.4 + self.rng.random() * 0.8)
            if s > bs:
                bs, best = s, p
        return best

    def night_probe(self, obs: Observation) -> int:
        B = self.beliefs(obs)
        done = {r.target for r in obs.probes}
        best, bs = -1, -1e9
        for p in obs.alive_ids:
            if p == self.seat or p in done:
                continue
            s = B.mafia[p] + self.rng.random() * 0.05
            if s > bs:
                bs, best = s, p
        return best
