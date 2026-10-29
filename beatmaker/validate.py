"""Validation and auto-fix for Beat objects.

Rules enforced:
- drums.arrangement length == bars  (structural, caught by schema too)
- every drum grid is exactly 16 chars of [xXg.]
- every arrangement entry references a known pattern
- notes: start_beat < bars*4, start_beat + dur_beat <= bars*4
- pitches: 0-127, vel: 1-127 (structural, caught by schema)
- melodic pitches are in the declared key+scale (auto-fix: snap to nearest)

Returns a list of human-readable warning strings.
Auto-fixes are applied in-place on the Beat object.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from beatmaker.schema import GRID_PATTERN, KEY_MIDI_ROOT, SCALE_INTERVALS, Beat, Note

if TYPE_CHECKING:
    pass

# ---------------------------------------------------------------------------
# Scale helpers
# ---------------------------------------------------------------------------


def build_scale_set(key: str, scale: str) -> set[int]:
    """Return the set of MIDI pitch classes (0-11) that belong to key+scale."""
    root = KEY_MIDI_ROOT[key]
    intervals = SCALE_INTERVALS[scale]
    return {(root + i) % 12 for i in intervals}


def nearest_in_scale(pitch: int, key: str, scale: str) -> int:
    """Return the closest MIDI pitch that is in the given key+scale.

    If there is a tie, the lower pitch wins.
    """
    scale_classes = build_scale_set(key, scale)
    if pitch % 12 in scale_classes:
        return pitch  # already in scale

    # Search outward ±1 semitone at a time up to 6 steps
    for delta in range(1, 7):
        for candidate in (pitch - delta, pitch + delta):
            if 0 <= candidate <= 127 and candidate % 12 in scale_classes:
                return candidate

    # Fallback: return original (edge-case for very unusual scales)
    return pitch


# ---------------------------------------------------------------------------
# Validation entry point
# ---------------------------------------------------------------------------


def validate_beat(beat: Beat) -> list[str]:
    """Validate a Beat and auto-fix issues in-place.

    Returns a list of warning strings (empty = no issues).
    """
    warnings: list[str] = []
    total_beats = beat.bars * 4  # assumes 4/4

    # --- Drums ---
    warnings.extend(_validate_drums(beat))

    # --- Melodic tracks ---
    for track in beat.tracks:
        warnings.extend(_validate_track(beat, track, total_beats))

    return warnings


# ---------------------------------------------------------------------------
# Drum validation
# ---------------------------------------------------------------------------


def _validate_drums(beat: Beat) -> list[str]:
    warnings: list[str] = []

    # arrangement length
    arr_len = len(beat.drums.arrangement)
    if arr_len != beat.bars:
        warnings.append(
            f"drums.arrangement length {arr_len} != bars {beat.bars}; "
            "truncating/padding to match"
        )
        if arr_len > beat.bars:
            beat.drums.arrangement = beat.drums.arrangement[: beat.bars]
        else:
            # pad with the first pattern name, or "main" as fallback
            filler = beat.drums.arrangement[0] if beat.drums.arrangement else "main"
            beat.drums.arrangement = beat.drums.arrangement + [filler] * (
                beat.bars - arr_len
            )

    # every arrangement entry must reference a known pattern
    known = set(beat.drums.patterns.keys())
    for i, name in enumerate(beat.drums.arrangement):
        if name not in known:
            # if there's at least one pattern, use the first; else create empty
            if known:
                fallback = next(iter(known))
                warnings.append(
                    f"drums.arrangement[{i}] '{name}' not in patterns; "
                    f"replaced with '{fallback}'"
                )
                beat.drums.arrangement[i] = fallback
            else:
                warnings.append(
                    f"drums.arrangement[{i}] '{name}' not in patterns "
                    "and no patterns exist; left as-is"
                )

    # grid strings
    for pattern_name, drums in beat.drums.patterns.items():
        for drum_name, grid in drums.items():
            fixed, ws = _fix_grid(pattern_name, drum_name, grid)
            if ws:
                warnings.extend(ws)
                beat.drums.patterns[pattern_name][drum_name] = fixed

    return warnings


def _fix_grid(pattern_name: str, drum_name: str, grid: str) -> tuple[str, list[str]]:
    """Return (fixed_grid, warnings)."""
    warnings: list[str] = []
    prefix = f"Pattern '{pattern_name}' drum '{drum_name}'"

    # Replace any invalid characters with '.'
    clean = re.sub(r"[^xXg.]", ".", grid)
    if clean != grid:
        warnings.append(f"{prefix}: invalid chars replaced with '.': '{grid}' -> '{clean}'")

    # Pad or truncate to exactly 16 chars
    if len(clean) < 16:
        padded = clean.ljust(16, ".")
        warnings.append(f"{prefix}: grid too short ({len(clean)}), right-padded: '{padded}'")
        clean = padded
    elif len(clean) > 16:
        trimmed = clean[:16]
        warnings.append(f"{prefix}: grid too long ({len(clean)}), truncated: '{trimmed}'")
        clean = trimmed

    return clean, warnings


# ---------------------------------------------------------------------------
# Melodic track validation
# ---------------------------------------------------------------------------


def _validate_track(beat: Beat, track, total_beats: float) -> list[str]:
    warnings: list[str] = []
    fixed_notes: list[Note] = []

    for i, note in enumerate(track.notes):
        note_warnings: list[str] = []
        loc = f"Track '{track.name}' note[{i}]"

        # Clamp pitch
        pitch = max(0, min(127, note.pitch))
        if pitch != note.pitch:
            note_warnings.append(f"{loc}: pitch {note.pitch} clamped to {pitch}")
            note.pitch = pitch

        # Clamp vel
        vel = max(1, min(127, note.vel))
        if vel != note.vel:
            note_warnings.append(f"{loc}: vel {note.vel} clamped to {vel}")
            note.vel = vel

        # Clamp start_beat
        start = max(0.0, note.start_beat)
        if start >= total_beats:
            note_warnings.append(
                f"{loc}: start_beat {note.start_beat} >= total_beats {total_beats}; note dropped"
            )
            warnings.extend(note_warnings)
            continue  # drop this note

        if start != note.start_beat:
            note_warnings.append(
                f"{loc}: start_beat {note.start_beat} clamped to {start}"
            )
            note.start_beat = start

        # Clamp dur_beat so note doesn't exceed total length
        max_dur = total_beats - note.start_beat
        dur = min(note.dur_beat, max_dur)
        if dur <= 0:
            dur = 0.25  # minimum 16th note
        if dur != note.dur_beat:
            note_warnings.append(
                f"{loc}: dur_beat {note.dur_beat} clamped to {dur}"
            )
            note.dur_beat = dur

        # Snap pitch to scale (melodic tracks only — not fx which may be chromatic)
        if track.role != "fx":
            snapped = nearest_in_scale(note.pitch, beat.key, beat.scale)
            if snapped != note.pitch:
                note_warnings.append(
                    f"{loc}: pitch {note.pitch} not in {beat.key} {beat.scale}; "
                    f"snapped to {snapped}"
                )
                note.pitch = snapped

        warnings.extend(note_warnings)
        fixed_notes.append(note)

    track.notes = fixed_notes
    return warnings
