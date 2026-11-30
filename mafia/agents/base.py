"""Abstract Agent.

Owner: Fatema   Milestone: M1

An agent never sees the Game. The Director gives it:
  reset(obs)          once, at the start (own role, Mafia partner)
  observe(event)      every public event, as it happens
  observe_probe(r)    the Detective's private result
and asks for a decision by passing a fresh Observation.
"""
from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Optional, Sequence

import numpy as np

from ..core.events import Event, Observation, ProbeResult, Speech, Vote
from .params import AgentParams


class Agent(ABC):
    name = "Agent"
    technique = ""

    def __init__(self, seat: int, seed: int = 0,
                 params: Optional[AgentParams] = None) -> None:
        self.seat = seat
        self.rng = random.Random(seed)
        self.params = params or AgentParams()
        self.role = -1
        self.team: set[int] = {seat}
        self._nprng: Optional[np.random.Generator] = None

    @property
    def nprng(self) -> np.random.Generator:
        if self._nprng is None:
            self._nprng = np.random.default_rng(self.rng.getrandbits(63))
        return self._nprng

    # -- lifecycle
    def reset(self, obs: Observation) -> None:
        self.role = obs.role
        self.team = {self.seat, *obs.teammates}

    def observe(self, event: Event) -> None:
        pass

    def observe_probe(self, probe: ProbeResult) -> None:
        pass

    def beliefs(self, obs: Observation):
        """Posterior over who is Mafia, if this agent keeps one (else None)."""
        return None

    def night_reason(self, obs: Observation, kind: str, target: int) -> str:
        """One-line explanation of a night move ("kill" | "protect" | "probe"),
        for the spectator view. Brains that keep no beliefs have none to give."""
        return ""

    # -- decisions
    @abstractmethod
    def speak(self, obs: Observation, rnd: int) -> Speech: ...

    @abstractmethod
    def reply(self, obs: Observation, challenger: int, kind: str) -> Speech: ...

    @abstractmethod
    def vote(self, obs: Observation,
             votes: Sequence[tuple[int, int]]) -> Vote: ...

    @abstractmethod
    def night_kill(self, obs: Observation) -> int: ...

    @abstractmethod
    def night_protect(self, obs: Observation) -> int: ...

    @abstractmethod
    def night_probe(self, obs: Observation) -> int: ...
