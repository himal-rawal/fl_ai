"""Tests for beatmaker.validate — validation and auto-fix logic."""

from __future__ import annotations

import copy
import json
import pathlib

import pytest

from beatmaker.schema import Beat
from beatmaker.validate import (
    build_scale_set,
    nearest_in_scale,
    validate_beat,
)

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "trap_140.json"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_fixture() -> Beat:
    data = json.loads(FIXTURE.read_text())
    return Beat.model_validate(data)


# ---------------------------------------------------------------------------
# Scale helpers
# ---------------------------------------------------------------------------


class TestScaleHelpers:
    def test_a_minor_scale_set(self):
        s = build_scale_set("A", "minor")
        # A minor: A B C D E F G  -> pitch classes 9 11 0 2 4 5 7
        assert s == {9, 11, 0, 2, 4, 5, 7}

    def test_c_major_scale_set(self):
        s = build_scale_set("C", "major")
        assert s == {0, 2, 4, 5, 7, 9, 11}

    def test_nearest_in_scale_already_in(self):
        # A (69) is in A minor
        assert nearest_in_scale(69, "A", "minor") == 69

    def test_nearest_in_scale_snap_up(self):
        # A# / Bb (70) is NOT in A minor; nearest is B (71) or A (69)
        result = nearest_in_scale(70, "A", "minor")
        assert result in (69, 71)

    def test_nearest_in_scale_boundary(self):
        # Pitch 0 (C) is in C major
        assert nearest_in_scale(0, "C", "major") == 0

    def test_nearest_in_scale_pentatonic(self):
        # F# pentatonic minor: F# A B C# E  -> 6 9 11 1 4
        s = build_scale_set("F#", "pentatonic_minor")
        assert 6 in s  # F#
        assert 9 in s  # A


# ---------------------------------------------------------------------------
# Clean fixture — no warnings expected
# ---------------------------------------------------------------------------


class TestCleanFixture:
    def test_fixture_loads(self):
        beat = load_fixture()
        assert beat.bpm == 140
        assert beat.bars == 8
        assert beat.key == "A"
        assert beat.scale == "minor"

    def test_fixture_no_warnings(self):
        beat = load_fixture()
        warnings = validate_beat(beat)
        assert warnings == [], f"Unexpected warnings: {warnings}"

    def test_arrangement_length(self):
        beat = load_fixture()
        assert len(beat.drums.arrangement) == beat.bars


# ---------------------------------------------------------------------------
# Drum grid validation
# ---------------------------------------------------------------------------


class TestDrumGridValidation:
    def test_short_grid_is_padded(self):
        beat = load_fixture()
        beat.drums.patterns["main"]["kick"] = "x...x..."  # 8 chars
        warnings = validate_beat(beat)
        assert any("too short" in w for w in warnings)
        assert len(beat.drums.patterns["main"]["kick"]) == 16

    def test_long_grid_is_truncated(self):
        beat = load_fixture()
        beat.drums.patterns["main"]["kick"] = "x...x...x...x...XXXX"  # 21 chars
        warnings = validate_beat(beat)
        assert any("too long" in w for w in warnings)
        assert len(beat.drums.patterns["main"]["kick"]) == 16

    def test_invalid_chars_replaced(self):
        beat = load_fixture()
        beat.drums.patterns["main"]["kick"] = "x...x??.x...x..."  # '?' is invalid
        warnings = validate_beat(beat)
        assert any("invalid chars" in w for w in warnings)
        grid = beat.drums.patterns["main"]["kick"]
        import re
        assert re.match(r"^[xXg.]{16}$", grid)

    def test_arrangement_too_long_truncated(self):
        beat = load_fixture()
        beat.drums.arrangement.append("main")  # 9 entries for 8 bars
        warnings = validate_beat(beat)
        assert any("arrangement" in w.lower() for w in warnings)
        assert len(beat.drums.arrangement) == 8

    def test_arrangement_too_short_padded(self):
        beat = load_fixture()
        beat.drums.arrangement = beat.drums.arrangement[:4]  # 4 entries for 8 bars
        warnings = validate_beat(beat)
        assert any("arrangement" in w.lower() for w in warnings)
        assert len(beat.drums.arrangement) == 8

    def test_unknown_pattern_replaced(self):
        beat = load_fixture()
        beat.drums.arrangement[2] = "nonexistent_pattern"
        warnings = validate_beat(beat)
        assert any("not in patterns" in w for w in warnings)
        assert beat.drums.arrangement[2] in beat.drums.patterns


# ---------------------------------------------------------------------------
# Note timing validation
# ---------------------------------------------------------------------------


class TestNoteTimingValidation:
    def _beat_with_note(self, pitch=69, start=0.0, dur=1.0, vel=90):
        beat = load_fixture()
        beat.tracks[0].notes = [
            beat.tracks[0].notes[0].__class__(
                pitch=pitch, start_beat=start, dur_beat=dur, vel=vel
            )
        ]
        return beat

    def test_note_past_end_dropped(self):
        beat = load_fixture()
        total = beat.bars * 4  # 32
        # Add a note starting at or after the end
        beat.tracks[0].notes.append(
            beat.tracks[0].notes[0].__class__(
                pitch=45, start_beat=32.0, dur_beat=1.0, vel=80
            )
        )
        original_count = len(beat.tracks[0].notes)
        warnings = validate_beat(beat)
        assert any("dropped" in w for w in warnings)
        assert len(beat.tracks[0].notes) == original_count - 1

    def test_note_dur_clamped_to_end(self):
        beat = load_fixture()
        # Note starting at beat 31.5, dur=2 -> extends to 33.5 > 32
        beat.tracks[0].notes = [
            beat.tracks[0].notes[0].__class__(
                pitch=45, start_beat=31.5, dur_beat=2.0, vel=80
            )
        ]
        warnings = validate_beat(beat)
        assert any("dur_beat" in w for w in warnings)
        assert beat.tracks[0].notes[0].dur_beat <= 0.5  # 32 - 31.5

    def test_negative_start_clamped(self):
        from beatmaker.schema import Note
        beat = load_fixture()
        # Bypass pydantic ge=0 constraint to test validate.py clamping
        bad_note = Note.model_construct(pitch=45, start_beat=-1.0, dur_beat=1.0, vel=80)
        beat.tracks[0].notes = [bad_note]
        warnings = validate_beat(beat)
        assert any("clamped" in w for w in warnings)
        assert beat.tracks[0].notes[0].start_beat >= 0.0


# ---------------------------------------------------------------------------
# Pitch / scale validation
# ---------------------------------------------------------------------------


class TestPitchScaleValidation:
    def test_out_of_scale_pitch_snapped(self):
        beat = load_fixture()
        # A# (70) is NOT in A minor — should be snapped
        beat.tracks[0].notes = [
            beat.tracks[0].notes[0].__class__(
                pitch=70, start_beat=0.0, dur_beat=1.0, vel=90
            )
        ]
        warnings = validate_beat(beat)
        assert any("snapped" in w for w in warnings)
        result_pitch = beat.tracks[0].notes[0].pitch
        from beatmaker.validate import build_scale_set
        scale_classes = build_scale_set("A", "minor")
        assert result_pitch % 12 in scale_classes

    def test_in_scale_pitch_unchanged(self):
        """A beat with only in-scale notes should produce no 'snapped' warnings."""
        from beatmaker.schema import Note, Track, DrumPatterns, Beat
        # Build a minimal beat with a single in-scale note (A4 = 69, in A minor)
        note = Note(pitch=69, start_beat=0.0, dur_beat=1.0, vel=90)
        track = Track(name="Test", role="lead", notes=[note])
        drums = DrumPatterns(
            patterns={"p": {"kick": "x..............."}},
            arrangement=["p"],
        )
        beat = Beat(title="Test", bpm=120, key="A", scale="minor", bars=1, drums=drums, tracks=[track])
        warnings = validate_beat(beat)
        assert not any("snapped" in w for w in warnings)
        assert beat.tracks[0].notes[0].pitch == 69

    def test_fx_track_pitch_not_snapped(self):
        beat = load_fixture()
        # fx tracks are exempt from scale snapping
        from beatmaker.schema import Note, Track
        fx_track = Track(
            name="FX Riser",
            role="fx",
            notes=[Note(pitch=70, start_beat=0.0, dur_beat=1.0, vel=80)],
        )
        beat.tracks.append(fx_track)
        warnings = validate_beat(beat)
        # No snap warning for the fx track note
        fx_warns = [w for w in warnings if "FX Riser" in w and "snapped" in w]
        assert fx_warns == []
        # pitch unchanged
        assert beat.tracks[-1].notes[0].pitch == 70
