"""Roles, character names, table configuration.

Owner: Fatema   Milestone: M1
"""
from __future__ import annotations

from dataclasses import dataclass

# Role codes. Plain ints so they can index numpy arrays directly.
VILLAGER, MAFIA, DOCTOR, DETECTIVE = 0, 1, 2, 3
ROLE_NAMES = ("Villager", "Mafia", "Doctor", "Detective")

TOWN, MAFIA_TEAM = "town", "mafia"  # winner labels

NAMES = (
    "Ayesha", "Bilal", "Hamza", "Sana", "Zain", "Mehreen", "Usman", "Hira",
    "Faisal", "Noor", "Rida", "Taimur", "Maryam", "Saad", "Iqra",
)


def is_town(role: int) -> bool:
    return role != MAFIA


@dataclass(frozen=True)
class GameConfig:
    """Table setup. Defaults give the 9-seat game from the proposal."""

    n: int = 9
    n_mafia: int = 2
    max_days: int = 20          # safety limit; reaching it counts as a Mafia win
    reveal_roles: bool = False  # True: a dead player's role is shown to everyone.
                                # Default False matches the prototype's "Roles stay
                                # secret" mode (the one behind the proposal's numbers).

    def __post_init__(self) -> None:
        if self.n_mafia < 1:
            raise ValueError("need at least one Mafia")
        if self.n - self.n_mafia < 2:
            raise ValueError("need room for a Doctor and a Detective")
        if 2 * self.n_mafia >= self.n:
            raise ValueError("Mafia would start with parity")
        if self.n > len(NAMES):
            raise ValueError(f"at most {len(NAMES)} seats")

    @property
    def n_villagers(self) -> int:
        return self.n - self.n_mafia - 2

    def role_pool(self) -> list[int]:
        return ([MAFIA] * self.n_mafia + [DOCTOR, DETECTIVE]
                + [VILLAGER] * self.n_villagers)
