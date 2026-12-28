"""AstroSync: audio-reactive dual galaxy projector control framework."""

from astrosync.config import AstroSyncConfig
from astrosync.protocol import ProjectorState, SyncFrame

__version__ = "0.1.0"

__all__ = ["AstroSyncConfig", "ProjectorState", "SyncFrame", "__version__"]
