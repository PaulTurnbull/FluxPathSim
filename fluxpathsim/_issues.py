"""Design issue record shared by the model checks and the geometry modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Issue:
    level: Literal["error", "warning"]
    field: str
    message: str
    #: other inputs that can fix this issue (besides ``field``), most likely first (render aid, Paul 2026-11-21).
    #: Not part of equality, so checks written as ``Issue(level, field, message) in issues`` still hold.
    related: tuple = field(default=(), compare=False)
    #: the part of the cross-section this error stops from being drawn: "stator", "rotor", "winding" or ""
    part: str = field(default="", compare=False)
