"""Listing Brief: turn a local contest listing note into a structured brief."""

from .compose import compose_brief
from .schema import ListingBrief

__all__ = ["ListingBrief", "compose_brief"]
__version__ = "0.1.0"
