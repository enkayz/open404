"""Open404-Live: Clean-room Python integration suite.

For use with Roland SP-404MKII and Ableton Live. Not affiliated with or
endorsed by Roland Corporation or Ableton AG.
"""

from __future__ import annotations

from open404.core import constants
from open404.core.models import (
    BusFXState,
    BusRoute,
    LoopMode,
    MidiMode,
    PadEnvelope,
    PadSlot,
    PatternEvent,
    PatternSlot,
    SPProject,
)

__version__ = "1.0.0"
__license__ = "MIT"
DISCLAIMER = (
    "For use with Roland SP-404MKII and Ableton Live. "
    "Not affiliated with or endorsed by Roland Corporation or Ableton AG."
)

__all__ = [
    "BusFXState",
    "BusRoute",
    "DISCLAIMER",
    "LoopMode",
    "MidiMode",
    "PadEnvelope",
    "PadSlot",
    "PatternEvent",
    "PatternSlot",
    "SPProject",
    "__license__",
    "__version__",
    "constants",
]
