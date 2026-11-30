"""Re-export. AgentParams lives in mafia.core.params so that the belief layer can
use it without importing the agents package (which would be a circular import)."""
from ..core.params import AgentParams

__all__ = ["AgentParams"]
