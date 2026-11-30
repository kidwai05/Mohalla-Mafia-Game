"""Events, actions and Observation.

Owner: Fatema   Milestone: M1

Observation is the ONLY thing an agent ever sees: the public log plus the
agent's own private facts. Agents never receive the Game object.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ---------------------------------------------------------------- public log
# kind: accuse | vote | defend | claim | pass | night | save | death
@dataclass(frozen=True)
class Event:
    kind: str
    day: int
    actor: int = -1                 # who did it (-1 for night/save/death)
    target: int = -1                # accused / voted for / victim / dead player
    verdict: str = ""               # claim: "mafia" | "innocent"
    reason: str = ""                # the "Because" line (accuse / vote)
    accused: tuple[int, ...] = ()   # night: everyone the victim had accused
    role: int = -1                  # death: revealed role, -1 if hidden
    how: str = ""                   # death: "night" | "vote"


@dataclass(frozen=True)
class ProbeResult:
    """Detective's private result."""
    night: int
    target: int
    mafia: bool


# ------------------------------------------------------------ agent outputs
# kind: accuse | defend | claim | pass | stand | reply
@dataclass(frozen=True)
class Speech:
    kind: str
    target: int = -1
    text: str = ""
    why: str = ""
    verdict: str = ""                       # claim only
    counter: Optional[tuple[int, str]] = None   # reply only: (target, why)


@dataclass(frozen=True)
class Vote:
    target: int                             # -1 = abstain
    why: str = ""


# ------------------------------------------------ transcript items (Director)
@dataclass(frozen=True)
class Message:
    """A spoken line, for display. The matching Event (if any) follows it."""
    seat: int
    round: int
    speech: Speech


@dataclass(frozen=True)
class NightResult:
    victim: Optional[int]
    saved: bool
    probe: Optional[ProbeResult]


@dataclass(frozen=True)
class VoteResult:
    eliminated: Optional[int]
    counts: dict
    tie: bool


@dataclass(frozen=True)
class Phase:
    """Marker the UI uses to switch scenes: night | dawn | day | round2 | vote."""
    phase: str
    day: int


@dataclass(frozen=True)
class NightMove:
    seat: int           # who acted
    target: int
    why: str = ""


@dataclass(frozen=True)
class NightActions:
    """Secret night moves. Only ever shown to spectators or to a dead human."""
    day: int
    kill: Optional[NightMove] = None
    protect: Optional[NightMove] = None
    probe: Optional[NightMove] = None


@dataclass(frozen=True)
class GameOver:
    winner: str          # "town" | "mafia"
    day: int
    timed_out: bool = False


# --------------------------------------------------------------- observation
@dataclass(frozen=True)
class Observation:
    seat: int
    role: int
    day: int
    phase: str
    n_mafia: int
    names: tuple[str, ...]
    alive: tuple[bool, ...]
    log: tuple[Event, ...]
    teammates: tuple[int, ...] = ()          # other Mafia (Mafia only)
    probes: tuple[ProbeResult, ...] = ()     # Detective only
    last_protect: int = -1                   # Doctor only

    @property
    def n(self) -> int:
        return len(self.names)

    @property
    def alive_ids(self) -> list[int]:
        return [i for i, a in enumerate(self.alive) if a]
