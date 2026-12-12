"""AgenticECO episode runtime for the TaiWei backend.

The package intentionally separates orchestration from provider implementations.
The bundled deterministic providers are smoke fixtures, not real sub-agents or
EDA sign-off tools.
"""

from .orchestrator import EpisodeOrchestrator

__all__ = ["EpisodeOrchestrator"]

