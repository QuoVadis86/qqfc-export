"""Shared single-player movement profiles. Effects have separate version checks."""

from pathlib import Path

# Search the old flat command names only after the public package.
__path__.append(str(Path(__file__).with_name("_compat")))

MOVEMENT_PROTOCOLS = (4006, 14924, 15327)
