"""Importing this package registers every probe."""

from . import control, core, platform  # noqa: F401
from .base import BLOCKS, REGISTRY, ProbeContext, ProbeSpec, execute

# Keep the registry in building-block order everywhere it is iterated.
_ordered = sorted(REGISTRY.values(), key=lambda s: BLOCKS.index(s.block))
REGISTRY.clear()
REGISTRY.update({s.id: s for s in _ordered})

__all__ = ["BLOCKS", "REGISTRY", "ProbeContext", "ProbeSpec", "execute"]
