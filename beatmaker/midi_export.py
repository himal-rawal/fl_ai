"""MIDI export: Beat -> multi-track .mid file.

Layout:
- Track 0: tempo track only (no notes)
- One track per melodic Track in beat.tracks
- One drum track (channel 9 in mido = MIDI channel 10)

Timing:
- 480 PPQ (ticks per beat)
- Swing: applied to even-numbered 16th steps (steps 1, 3, 5, ... = the
  "off-beats" in each group of 2).  Swing amount 0.0 = straight,
  0.5 = triplet feel (swing ratio 2:1), 0.75 = heavy swing.

Drum velocity per grid char:
- 'X': 110 (accent)
- 'x': 90  (normal)
- 'g': 45  (ghost)
"""

from __future__ import annotations

import pathlib
from typing import Union

import mido

from beatmaker.schema import (
    GM_DRUMS,
    GRID_VELOCITY,
    Beat,
    DrumPatterns,
    Note,
    Track,
)

PPQ = 480
DRUM_CHANNEL = 9  # mido uses 0-indexed; channel 10 = index 9


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def export_midi(beat: Beat, path: Union[str, pathlib.Path]) -> pathlib.Path:
    """Convert *beat* to a multi-track MIDI file and write it to *path*.

    Returns the resolved path.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    mid = mido.MidiFile(type=1, ticks_per_beat=PPQ)

    # Track 0: tempo
    tempo_track = _make_tempo_track(beat.bpm)
    mid.tracks.append(tempo_track)

    # Melodic tracks
    for track in beat.tracks:
        midi_track = _make_melodic_track(track, beat.bars, PPQ)
        mid.tracks.append(midi_track)

    # Drum track
    drum_track = _make_drum_track(beat.drums, beat.bars, beat.swing, PPQ)
    mid.tracks.append(drum_track)

    mid.save(str(path))
    return path


# ---------------------------------------------------------------------------
# Tempo track
# ---------------------------------------------------------------------------


def _make_tempo_track(bpm: int) -> mido.MidiTrack:
    track = mido.MidiTrack()
    track.name = "Tempo"
    tempo_us = mido.bpm2tempo(bpm)  # microseconds per beat
    track.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


# ---------------------------------------------------------------------------
# Melodic track
# ---------------------------------------------------------------------------


def _make_melodic_track(track: Track, bars: int, ppq: int) -> mido.MidiTrack:
    """Convert a melodic Track to a mido MidiTrack (absolute ticks -> delta)."""
    midi_track = mido.MidiTrack()
    midi_track.name = track.name

    # Build (tick, type, pitch, vel) events
    events: list[tuple[int, str, int, int]] = []
    total_ticks = bars * 4 * ppq

    for note in track.notes:
        on_tick = _beats_to_ticks(note.start_beat, ppq)
        off_tick = _beats_to_ticks(note.start_beat + note.dur_beat, ppq)
        on_tick = min(on_tick, total_ticks - 1)
        off_tick = min(off_tick, total_ticks)
        events.append((on_tick, "note_on", note.pitch, note.vel))
        events.append((off_tick, "note_off", note.pitch, 0))

    events.sort(key=lambda e: (e[0], 0 if e[1] == "note_off" else 1))
    _append_events(midi_track, events)
    midi_track.append(mido.MetaMessage("end_of_track", time=0))
    return midi_track


# ---------------------------------------------------------------------------
# Drum track
# ---------------------------------------------------------------------------


def _make_drum_track(
    drums: DrumPatterns, bars: int, swing: float, ppq: int
) -> mido.MidiTrack:
    """Convert 16-step drum patterns to a MIDI track on channel 9."""
    midi_track = mido.MidiTrack()
    midi_track.name = "Drums"

    events: list[tuple[int, str, int, int]] = []
    step_dur_ticks = ppq // 4  # 16th note = PPQ/4 ticks (straight)

    for bar_idx, pattern_name in enumerate(drums.arrangement):
        pattern = drums.patterns.get(pattern_name, {})
        bar_start_ticks = bar_idx * 4 * ppq  # 4 beats per bar

        for drum_name, grid in pattern.items():
            midi_pitch = GM_DRUMS.get(drum_name)
            if midi_pitch is None:
                continue  # unknown drum name — skip

            for step, char in enumerate(grid):
                if char == ".":
                    continue
                vel = GRID_VELOCITY[char]

                # Swing: delay odd steps (1-indexed steps 2,4,6,...) by swing*step_dur
                on_tick = bar_start_ticks + _swing_tick(step, step_dur_ticks, swing)
                off_tick = on_tick + max(1, step_dur_ticks // 2)  # half-step duration

                events.append((on_tick, "note_on", midi_pitch, vel))
                events.append((off_tick, "note_off", midi_pitch, 0))

    events.sort(key=lambda e: (e[0], 0 if e[1] == "note_off" else 1))
    _append_events(midi_track, events, channel=DRUM_CHANNEL)
    midi_track.append(mido.MetaMessage("end_of_track", time=0))
    return midi_track


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _beats_to_ticks(beats: float, ppq: int) -> int:
    return round(beats * ppq)


def _swing_tick(step: int, step_dur: int, swing: float) -> int:
    """Return the tick offset for a 16th-note step, applying swing.

    Swing pairs steps: (0,1), (2,3), (4,5), ...
    The even step in each pair is straight; the odd step is delayed.
    swing=0   -> step lands at step*step_dur
    swing=0.5 -> triplet swing (ratio 2:1)
    swing=0.75 -> heavy swing
    """
    pair = step // 2
    position_in_pair = step % 2
    base = pair * 2 * step_dur  # start of the pair in ticks

    if position_in_pair == 0:
        return base
    else:
        # Without swing: base + step_dur
        # With swing:    base + step_dur * (1 + swing)  [capped to 2*step_dur - 1]
        delayed = base + round(step_dur * (1 + swing))
        return min(delayed, base + 2 * step_dur - 1)


def _append_events(
    track: mido.MidiTrack,
    events: list[tuple[int, str, int, int]],
    channel: int = 0,
) -> None:
    """Convert absolute-tick events to delta-tick mido messages and append."""
    current_tick = 0
    for abs_tick, msg_type, pitch, vel in events:
        delta = abs_tick - current_tick
        current_tick = abs_tick
        if msg_type == "note_on":
            track.append(
                mido.Message("note_on", channel=channel, note=pitch, velocity=vel, time=delta)
            )
        else:
            track.append(
                mido.Message("note_off", channel=channel, note=pitch, velocity=vel, time=delta)
            )
