"""ANSAPRA adaptive reading engine (API v2).

Public surface:
    AdaptiveEngine   orchestration (prepare / quiz / answer / feedback / profile)
    adaptive_bp      Flask blueprint mounted at /api/v2

Everything is standard library only, so the module can be shipped to the
production host as a plain directory next to app.py.
"""

from .engine import AdaptiveEngine, VERSION, get_engine
from .api import adaptive_bp

__all__ = ["AdaptiveEngine", "VERSION", "get_engine", "adaptive_bp"]