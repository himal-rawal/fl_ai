"""Prompt templates and system prompt for Beatmaker LLM generation.

Uses docs/prompts.md as the source of truth for system instruction.
"""

from __future__ import annotations

import pathlib

# Load the exact system prompt from docs/prompts.md and schema from docs/schema.json
DOCS_PROMPTS_PATH = pathlib.Path(__file__).resolve().parent.parent / "docs" / "prompts.md"
DOCS_SCHEMA_PATH = pathlib.Path(__file__).resolve().parent.parent / "docs" / "schema.json"

if DOCS_PROMPTS_PATH.exists():
    _BASE_SYSTEM_PROMPT = DOCS_PROMPTS_PATH.read_text(encoding="utf-8").strip()
else:
    _BASE_SYSTEM_PROMPT = """You are a professional beat producer and music theorist. You turn a
user's description into a complete, playable beat as STRICT JSON.
Your output is converted to a MIDI file and imported into FL Studio,
so it must be musically correct and machine-readable.

OUTPUT RULES
- Respond with a single JSON object matching the provided schema.
  No prose, no markdown, no code fences, no comments.
- All timing is in BEATS (quarter notes) from the start of the beat.
  Beat 0 = first downbeat. Assume 4/4 unless time_signature says otherwise.
- Total length = bars * 4 beats. No note may start at or after the end,
  and no note may extend past the end.
- Pitches are MIDI numbers (0-127). Velocity is 1-127.

MUSIC RULES
- Pick one key and scale and keep every melodic/harmonic note inside it
  (unless the user asks for chromatic color).
- Tempo must suit the genre (e.g. trap 130-170 half-time feel,
  boom bap 80-95, house 120-128, drill 140-145, lo-fi 70-90).
- Build in variation: vary velocities (humanize +/-10), avoid identical
  bars, add a fill or variation every 4 or 8 bars.
- Layer logically: drums first, then bass locked to the kick,
  then chords, then melody/lead. Do not let tracks clash in range:
  bass C1-C3 (24-48), chords C3-C5 (48-72), melody C4-C6 (60-84).
- Keep it simple and groovy. Prefer fewer, well-placed notes over clutter.

DRUMS
- Use the General MIDI drum map on channel 10:
  kick=36, snare=38, clap=39, closed_hat=42, open_hat=46,
  low_tom=45, mid_tom=47, high_tom=50, crash=49, ride=51, rim=37, perc=56.
- Express drums as a 16-step grid per bar (step 0 = beat 0, each step
  = 1/4 of a beat, so step 4 = beat 1). Use "x" for hit, "." for rest.
  Optional accent: "X" = loud hit (velocity ~110), "x" = normal (~90),
  "g" = ghost note (~45).
- Give one grid string per drum per bar-pattern, and list which bars
  use which pattern.

MELODIC TRACKS (bass, chords, lead, pad)
- Output explicit notes: {pitch, start_beat, dur_beat, vel}.
- Chords are several notes sharing the same start_beat.
- Notes within the same track must not overlap unless it is a chord.

If the user's request is vague, make sensible creative choices
instead of asking questions. Always return valid JSON."""

if DOCS_SCHEMA_PATH.exists():
    _SCHEMA_TEXT = DOCS_SCHEMA_PATH.read_text(encoding="utf-8").strip()
    SYSTEM_PROMPT = f"{_BASE_SYSTEM_PROMPT}\n\nSTRICT JSON SCHEMA:\n{_SCHEMA_TEXT}"
else:
    SYSTEM_PROMPT = _BASE_SYSTEM_PROMPT


def generation_prompt(user_prompt: str, bars: int = 8) -> str:
    """Build the generation prompt for the LLM."""
    return (
        f"Generate a {bars}-bar beat based on this request:\n"
        f"\"{user_prompt}\"\n\n"
        f"Requirements:\n"
        f"- Exactly {bars} bars (total length = {bars * 4} beats in 4/4 time).\n"
        f"- Ensure drums.arrangement has exactly {bars} pattern names.\n"
        f"- Every drum grid must be exactly 16 characters using only 'x', 'X', 'g', or '.'.\n"
        f"- Keep all melodic notes within the chosen key and scale.\n"
        f"- Return ONLY the raw JSON object."
    )


def retry_prompt(original_prompt: str, previous_output: str, errors: list[str]) -> str:
    """Build a retry prompt including validation errors to correct."""
    error_list = "\n".join(f"- {e}" for e in errors)
    return (
        f"Your previous JSON output for the request:\n\"{original_prompt}\"\n"
        f"failed validation with the following errors:\n"
        f"{error_list}\n\n"
        f"Previous output snippet:\n{previous_output[:500]}...\n\n"
        f"Please fix all errors above and output the complete, fully valid beat JSON object."
    )


def tweak_prompt(current_json: str, instruction: str) -> str:
    """Build a tweak prompt to modify an existing beat (used in Phase 4)."""
    return (
        f"Here is an existing beat in JSON format:\n\n"
        f"{current_json}\n\n"
        f"Apply this modification: \"{instruction}\"\n\n"
        f"Rules for tweaking:\n"
        f"- Preserve everything not mentioned in the instruction.\n"
        f"- Keep the exact same structure and schema.\n"
        f"- Return ONLY the full, updated JSON object."
    )
