"""Reference agents: RandomAgent and HeuristicAgent.

Owner: Fatema   Milestone: M1

Neither keeps a belief. They are the baselines every other brain is compared to.
"""
from __future__ import annotations

from collections import Counter
from typing import Sequence

from ..core.config import DETECTIVE, MAFIA
from ..core.events import Observation, Speech, Vote
from .base import Agent
from .reasoning import heat_of


class RandomAgent(Agent):
    """Legal moves chosen uniformly at random; never claims anything."""
    name = "Random"
    technique = "Random choice (baseline)"

    def _others(self, obs):
        return [j for j in obs.alive_ids if j != self.seat]

    def _non_team(self, obs):
        return [j for j in obs.alive_ids if j not in self.team]

    def speak(self, obs, rnd):
        pool = self._non_team(obs) if obs.role == MAFIA else self._others(obs)
        if not pool or self.rng.random() < 0.5:
            return Speech("pass", text="...", why="No reason: chosen at random.")
        t = self.rng.choice(pool)
        return Speech("accuse", t, text=f"I accuse {obs.names[t]}.",
                      why="No reason: picked at random.")

    def reply(self, obs, challenger, kind):
        return Speech("reply", challenger, text="...",
                      why="No reason: random reply.")

    def vote(self, obs, votes):
        pool = self._non_team(obs) if obs.role == MAFIA else self._others(obs)
        if not pool:
            return Vote(-1)
        return Vote(self.rng.choice(pool), "No reason: picked at random.")

    def night_kill(self, obs):
        return self.rng.choice(self._non_team(obs))

    def night_protect(self, obs):
        return self.rng.choice([j for j in obs.alive_ids if j != obs.last_protect])

    def night_probe(self, obs):
        done = {r.target for r in obs.probes}
        pool = [j for j in self._others(obs) if j not in done]
        return self.rng.choice(pool) if pool else -1


class HeuristicAgent(Agent):
    """Fixed rules, no probabilities.

    Town: believe the first Detective claim; otherwise suspect whoever has been
    named most today, plus anyone who accused a player later proved Town.
    Mafia: pile onto whoever Town is already pointing at (never a partner).
    """
    name = "Heuristic"
    technique = "Hand-written rules (baseline)"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._announced: set[tuple[int, int]] = set()

    def reset(self, obs):
        super().reset(obs)
        self._announced.clear()

    # score + the single best reason for suspecting j
    def _suspicion(self, obs: Observation, j: int) -> tuple[float, str]:
        n = obs.names
        score, why = 0.0, ""

        def add(w, text):
            nonlocal score, why
            score += w
            if w > 0 and (not why or w >= 2):
                why = text

        first_claim = next((e for e in obs.log if e.kind == "claim"
                            and obs.alive[e.actor]), None)
        if first_claim and first_claim.target == j and first_claim.actor != j:
            if first_claim.verdict == "mafia":
                add(5, f"{n[first_claim.actor]} says they are the Detective and "
                       f"named {n[j]} as Mafia.")
            else:
                score -= 3
        for r in obs.probes:
            if r.target == j:
                add(10 if r.mafia else -10, f"my own investigation showed {n[j]} is Mafia.")
        heat = heat_of(obs, j)
        if heat:
            add(1.0 * heat, f"{heat} player{'s' if heat > 1 else ''} named {n[j]} today.")
        for e in obs.log:
            if e.kind == "death" and e.role >= 0 and e.role != MAFIA:
                if any(x.kind == "accuse" and x.actor == j and x.target == e.target
                       for x in obs.log):
                    add(1.5, f"{n[j]} accused {n[e.target]}, who turned out to be Town.")
        return score, why

    def _target(self, obs, pool):
        scored = [(self._suspicion(obs, j), j) for j in pool]
        if not scored:
            return -1, 0.0, ""
        top = max(s[0][0] for s in scored)
        best = [j for (s, _), j in scored if s == top]
        j = self.rng.choice(best)
        s, why = next(x[0] for x in scored if x[1] == j)
        return j, s, why

    def _pool(self, obs):
        return [j for j in obs.alive_ids if j not in self.team]

    def speak(self, obs, rnd):
        # Detective: announce a Mafia result once
        if obs.role == DETECTIVE:
            for r in obs.probes:
                if (r.mafia and obs.alive[r.target]
                        and (r.night, r.target) not in self._announced):
                    self._announced.add((r.night, r.target))
                    return Speech("claim", r.target, verdict="mafia",
                                  text=f"I'm the Detective: {obs.names[r.target]} is Mafia.",
                                  why=f"My night {r.night} investigation says so.")
        pool = self._pool(obs)
        j, s, why = self._target(obs, pool)
        already = any(e.kind == "accuse" and e.actor == self.seat
                      and e.target == j and e.day == obs.day for e in obs.log)
        if j < 0 or already or (s <= 0 and rnd == 2):
            return Speech("pass", text="Nothing new from me.",
                          why="No rule fires for anyone right now.")
        if not why:
            why = "No evidence yet, so I am starting with a random name."
        return Speech("accuse", j, text=f"I suspect {obs.names[j]}.", why=why)

    def reply(self, obs, challenger, kind):
        return Speech("reply", challenger, text="I'm not the one.",
                      why="Nothing in my record supports that.")

    def vote(self, obs, votes):
        cnt = Counter(t for _, t in votes if t >= 0)
        pool = self._pool(obs)
        if not pool:
            return Vote(-1)
        best = max(pool, key=lambda j: (self._suspicion(obs, j)[0] + 0.5 * cnt[j],
                                        self.rng.random()))
        _, why = self._suspicion(obs, best)
        return Vote(best, why or f"Going with the crowd on {obs.names[best]}.")

    def night_kill(self, obs):
        pool = self._pool(obs)
        # prefer someone who accused a partner, else a random Town player
        hit = [j for j in pool if any(e.kind == "accuse" and e.actor == j
                                      and e.target in self.team for e in obs.log)]
        return self.rng.choice(hit or pool)

    def night_protect(self, obs):
        pool = [j for j in obs.alive_ids if j != obs.last_protect]
        if obs.day == 1 and self.seat in pool:
            return self.seat
        return max(pool, key=lambda j: (heat_of(obs, j) == 0, -heat_of(obs, j),
                                        self.rng.random()))

    def night_probe(self, obs):
        done = {r.target for r in obs.probes}
        pool = [j for j in obs.alive_ids if j != self.seat and j not in done]
        if not pool:
            return -1
        return max(pool, key=lambda j: (heat_of(obs, j), self.rng.random()))
