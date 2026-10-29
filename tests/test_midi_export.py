"""Tests for beatmaker.midi_export — MIDI generation.

We export the trap_140 fixture to a temp .mid file, read it back with mido,
and assert note counts, channels, timing, and tempo.
"""

from __future__ import annotations

import json
import pathlib
import tempfile
from collections import defaultdict

import mido
import pytest

from beatmaker.midi_export import PPQ, DRUM_CHANNEL, export_midi
from beatmaker.schema import Beat

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "trap_140.json"


def load_beat() -> Beat:
    data = json.loads(FIXTURE.read_text())
    return Beat.model_validate(data)


# ---------------------------------------------------------------------------
# Helpers to read back the .mid
# ---------------------------------------------------------------------------


def read_midi(path: pathlib.Path):
    return mido.MidiFile(str(path))


def collect_events(mid: mido.MidiFile):
    """Return a list of (abs_tick, channel, type, note, velocity) for all note events."""
    events = []
    for track in mid.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type in ("note_on", "note_off"):
                events.append(
                    (abs_tick, msg.channel, msg.type, msg.note, msg.velocity)
                )
    return events


def note_on_events(events):
    return [e for e in events if e[2] == "note_on" and e[4] > 0]


# ---------------------------------------------------------------------------
# Basic structure tests
# ---------------------------------------------------------------------------


class TestMidiStructure:
    def test_export_creates_file(self, tmp_path):
        beat = load_beat()
        out = tmp_path / "test.mid"
        result = export_midi(beat, out)
        assert result == out
        assert out.exists()

    def test_ppq_is_480(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        assert mid.ticks_per_beat == 480

    def test_track_count(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        # tempo track + len(beat.tracks) melodic + 1 drum track
        expected = 1 + len(beat.tracks) + 1
        assert len(mid.tracks) == expected

    def test_tempo_track_first(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        tempo_msgs = [m for m in mid.tracks[0] if m.type == "set_tempo"]
        assert len(tempo_msgs) == 1
        # 140 BPM -> ~428571 us/beat
        assert abs(tempo_msgs[0].tempo - mido.bpm2tempo(140)) < 10

    def test_track_names(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        names = [t.name for t in mid.tracks]
        assert "Tempo" in names
        assert "Drums" in names
        # All melodic track names present
        for track in beat.tracks:
            assert track.name in names


# ---------------------------------------------------------------------------
# Channel tests
# ---------------------------------------------------------------------------


class TestChannels:
    def test_drums_on_channel_9(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        drum_track = next(t for t in mid.tracks if t.name == "Drums")
        note_msgs = [m for m in drum_track if m.type == "note_on"]
        channels = {m.channel for m in note_msgs}
        assert channels == {DRUM_CHANNEL}  # channel 9 (0-indexed)

    def test_melodic_not_on_channel_9(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        melodic_tracks = [t for t in mid.tracks if t.name not in ("Tempo", "Drums")]
        for track in melodic_tracks:
            note_msgs = [m for m in track if m.type == "note_on"]
            for msg in note_msgs:
                assert msg.channel != DRUM_CHANNEL, (
                    f"Melodic track '{track.name}' has note on channel {DRUM_CHANNEL}"
                )


# ---------------------------------------------------------------------------
# Note count tests
# ---------------------------------------------------------------------------


class TestNoteCounts:
    def test_bass_note_count(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        bass_track = next(t for t in mid.tracks if t.name == "808 Bass")
        note_ons = [m for m in bass_track if m.type == "note_on" and m.velocity > 0]
        expected = len(beat.tracks[0].notes)
        assert len(note_ons) == expected

    def test_drum_notes_present(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        drum_track = next(t for t in mid.tracks if t.name == "Drums")
        note_ons = [m for m in drum_track if m.type == "note_on" and m.velocity > 0]
        assert len(note_ons) > 0

    def test_drum_count_matches_grid(self, tmp_path):
        """Count expected drum hits and compare to MIDI note_on events."""
        beat = load_beat()
        expected_hits = 0
        for bar_idx, pattern_name in enumerate(beat.drums.arrangement):
            pattern = beat.drums.patterns.get(pattern_name, {})
            for drum_name, grid in pattern.items():
                expected_hits += sum(1 for c in grid if c != ".")

        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        drum_track = next(t for t in mid.tracks if t.name == "Drums")
        actual_hits = sum(
            1 for m in drum_track if m.type == "note_on" and m.velocity > 0
        )
        assert actual_hits == expected_hits


# ---------------------------------------------------------------------------
# Timing tests
# ---------------------------------------------------------------------------


class TestTiming:
    def test_first_bass_note_at_tick_0(self, tmp_path):
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        bass_track = next(t for t in mid.tracks if t.name == "808 Bass")
        abs_tick = 0
        first_on = None
        for msg in bass_track:
            abs_tick += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                first_on = abs_tick
                break
        assert first_on == 0

    def test_total_length_correct(self, tmp_path):
        """The last note_off in any track should not exceed bars*4*PPQ ticks."""
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)
        max_tick = 0
        for track in mid.tracks:
            abs_tick = 0
            for msg in track:
                abs_tick += msg.time
                if msg.type in ("note_on", "note_off"):
                    max_tick = max(max_tick, abs_tick)
        total_ticks = beat.bars * 4 * PPQ
        assert max_tick <= total_ticks

    def test_kick_hits_at_expected_ticks(self, tmp_path):
        """In 'main' pattern, kick='x...x...x..x....':
        steps 0,4,8,11 -> ticks 0, PPQ, 2*PPQ, 2*PPQ+3*(PPQ//4)"""
        beat = load_beat()
        out = export_midi(beat, tmp_path / "t.mid")
        mid = read_midi(out)

        from beatmaker.schema import GM_DRUMS
        kick_pitch = GM_DRUMS["kick"]

        drum_track = next(t for t in mid.tracks if t.name == "Drums")
        abs_tick = 0
        kick_ticks = []
        for msg in drum_track:
            abs_tick += msg.time
            if msg.type == "note_on" and msg.note == kick_pitch and msg.velocity > 0:
                kick_ticks.append(abs_tick)

        step = PPQ // 4  # 16th note in ticks = 120
        # First bar kicks at steps 0, 4, 8, 11
        bar0_expected = {0, 4 * step, 8 * step, 11 * step}
        bar0_actual = {t for t in kick_ticks if t < 4 * PPQ}
        assert bar0_actual == bar0_expected


# ---------------------------------------------------------------------------
# Swing tests
# ---------------------------------------------------------------------------


class TestSwing:
    def test_swing_shifts_odd_steps(self, tmp_path):
        """With swing>0, odd 16th steps should be delayed vs straight timing."""
        beat = load_beat()
        beat.swing = 0.5  # triplet swing

        # Create a simple pattern with hats on every step for easy counting
        beat.drums.patterns["main"]["closed_hat"] = "x" * 16
        out = export_midi(beat, tmp_path / "swing.mid")
        mid = read_midi(out)

        from beatmaker.schema import GM_DRUMS
        hat_pitch = GM_DRUMS["closed_hat"]

        drum_track = next(t for t in mid.tracks if t.name == "Drums")
        abs_tick = 0
        hat_ticks = sorted(
            {
                (abs_tick := abs_tick + msg.time) or abs_tick  # accumulate in-place
                for msg in drum_track
                if msg.type == "note_on" and msg.note == hat_pitch and msg.velocity > 0
            }
        )
        # Re-compute properly
        abs_tick = 0
        hat_ticks = []
        for msg in drum_track:
            abs_tick += msg.time
            if msg.type == "note_on" and msg.note == hat_pitch and msg.velocity > 0:
                hat_ticks.append(abs_tick)

        hat_ticks = sorted(hat_ticks[:4])  # first 4 steps of bar 0
        step = PPQ // 4  # 120 ticks

        # Step 0 (even): tick 0
        assert hat_ticks[0] == 0
        # Step 1 (odd, swung): tick > step  (with swing=0.5: step * 1.5 = 180)
        assert hat_ticks[1] > step
        # Step 2 (even): tick 2*step = 240
        assert hat_ticks[2] == 2 * step
        # Step 3 (odd, swung): tick > 3*step
        assert hat_ticks[3] > 3 * step


# ---------------------------------------------------------------------------
# Parent dir creation
# ---------------------------------------------------------------------------


class TestParentDirCreation:
    def test_creates_parent_dirs(self, tmp_path):
        beat = load_beat()
        nested = tmp_path / "deep" / "nested" / "out.mid"
        export_midi(beat, nested)
        assert nested.exists()
