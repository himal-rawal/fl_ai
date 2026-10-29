"""Pydantic models for Beat JSON (matches docs/schema.json)."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GRID_PATTERN = re.compile(r"^[xXg.]{16}$")

KeyName = Literal[
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"
]

ScaleName = Literal[
    "major",
    "minor",
    "dorian",
    "phrygian",
    "mixolydian",
    "harmonic_minor",
    "pentatonic_minor",
    "pentatonic_major",
]

RoleName = Literal["bass", "chords", "lead", "pad", "arp", "fx"]

# MIDI note number for each key name (C4 = 60, but root here is just the
# chromatic class; used for scale calculations in validate.py).
KEY_MIDI_ROOT: dict[str, int] = {
    "C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4,
    "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11,
}

# Scale intervals (semitones from root)
SCALE_INTERVALS: dict[str, list[int]] = {
    "major":            [0, 2, 4, 5, 7, 9, 11],
    "minor":            [0, 2, 3, 5, 7, 8, 10],
    "dorian":           [0, 2, 3, 5, 7, 9, 10],
    "phrygian":         [0, 1, 3, 5, 7, 8, 10],
    "mixolydian":       [0, 2, 4, 5, 7, 9, 10],
    "harmonic_minor":   [0, 2, 3, 5, 7, 8, 11],
    "pentatonic_minor": [0, 3, 5, 7, 10],
    "pentatonic_major": [0, 2, 4, 7, 9],
}

# GM drum map (channel 10)
GM_DRUMS: dict[str, int] = {
    "kick": 36,
    "snare": 38,
    "clap": 39,
    "closed_hat": 42,
    "open_hat": 46,
    "low_tom": 45,
    "mid_tom": 47,
    "high_tom": 50,
    "crash": 49,
    "ride": 51,
    "rim": 37,
    "perc": 56,
}

# Velocity values per grid character
GRID_VELOCITY: dict[str, int] = {
    "X": 110,  # accent
    "x": 90,   # normal
    "g": 45,   # ghost
}

# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------


class Note(BaseModel):
    """A single melodic note."""

    pitch: Annotated[int, Field(ge=0, le=127)]
    start_beat: Annotated[float, Field(ge=0)]
    dur_beat: Annotated[float, Field(gt=0)]
    vel: Annotated[int, Field(ge=1, le=127)]


class Track(BaseModel):
    """A melodic track (bass, chords, lead, pad, arp, fx)."""

    name: str
    role: RoleName
    suggested_sound: str | None = None
    notes: list[Note] = Field(default_factory=list)


class DrumPatterns(BaseModel):
    """All named drum patterns and the per-bar arrangement.

    patterns: {"main": {"kick": "x...x...x...x...", ...}, ...}
    arrangement: ["main", "main", "fill", ...]  # length == bars
    """

    patterns: dict[str, dict[str, str]] = Field(default_factory=dict)
    arrangement: list[str] = Field(default_factory=list)

    @field_validator("patterns", mode="before")
    @classmethod
    def validate_grids(cls, v: dict) -> dict:
        for pattern_name, drums in v.items():
            for drum_name, grid in drums.items():
                if not GRID_PATTERN.match(grid):
                    raise ValueError(
                        f"Pattern '{pattern_name}' drum '{drum_name}': "
                        f"grid must be exactly 16 chars of [xXg.], got '{grid}'"
                    )
        return v


# ---------------------------------------------------------------------------
# Top-level Beat model
# ---------------------------------------------------------------------------


class Beat(BaseModel):
    """Root model for a complete beat."""

    title: str
    genre: str | None = None
    bpm: Annotated[int, Field(ge=40, le=220)]
    key: KeyName
    scale: ScaleName
    bars: Annotated[int, Field(ge=1, le=32)]
    time_signature: str = "4/4"
    swing: Annotated[float, Field(ge=0.0, le=0.75)] = 0.0
    drums: DrumPatterns
    tracks: list[Track] = Field(default_factory=list)

    @model_validator(mode="after")
    def arrangement_length_matches_bars(self) -> "Beat":
        arr_len = len(self.drums.arrangement)
        if arr_len != self.bars:
            raise ValueError(
                f"drums.arrangement length ({arr_len}) must equal bars ({self.bars})"
            )
        return self

    @model_validator(mode="after")
    def arrangement_references_known_patterns(self) -> "Beat":
        known = set(self.drums.patterns.keys())
        for i, name in enumerate(self.drums.arrangement):
            if name not in known:
                raise ValueError(
                    f"drums.arrangement[{i}] = '{name}' is not in drums.patterns"
                )
        return self
