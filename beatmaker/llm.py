"""LLM generation logic for Beatmaker using Google Gemini SDK.

Handles structured JSON generation, parsing, validation, and single retry on errors.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from google import genai
from google.genai import types
from pydantic import ValidationError

from beatmaker import config, prompts
from beatmaker.schema import Beat
from beatmaker.validate import validate_beat

logger = logging.getLogger(__name__)


def get_client(api_key: str | None = None) -> genai.Client:
    """Return an initialized Google GenAI client."""
    key = api_key or config.GEMINI_API_KEY
    if not key:
        raise ValueError(
            "Gemini API key is required. Set GEMINI_API_KEY or GOOGLE_API_KEY."
        )
    return genai.Client(api_key=key)


def extract_json_string(text: str) -> str:
    """Extract raw JSON substring from model output, handling markdown codeblocks."""
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]

    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]

    cleaned = cleaned.strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def parse_and_validate(raw_text: str) -> tuple[Beat | None, list[str]]:
    """Parse JSON string into Beat and run validation auto-fixes.

    Returns:
        (Beat, warnings) if successful.
        (None, error_messages) if parsing or schema validation failed.
    """
    json_str = extract_json_string(raw_text)
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as exc:
        return None, [f"JSONDecodeError: {exc}"]

    try:
        beat = Beat.model_validate(data)
    except ValidationError as exc:
        errors = [f"{err['loc']}: {err['msg']}" for err in exc.errors()]
        return None, errors
    except Exception as exc:
        return None, [f"Schema error: {exc}"]

    # Run musical and timing validation & auto-fixes
    warnings = validate_beat(beat)
    return beat, warnings


def _call_model(
    client: genai.Client,
    model_name: str,
    prompt: str,
    temperature: float = 0.7,
) -> str:
    """Call Gemini generate_content with JSON schema configuration."""
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=prompts.SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=temperature,
        ),
    )
    if not response or not response.text:
        raise RuntimeError("Empty response received from Gemini model.")
    return response.text


def generate_beat(
    user_prompt: str,
    options: dict[str, Any] | None = None,
    model: str | None = None,
    client: genai.Client | None = None,
) -> Beat:
    """Generate a Beat from user prompt with validation and automatic retry.

    Args:
        user_prompt: Natural language description of the beat.
        options: Dict with optional keys: 'bars', 'model', 'temperature', 'api_key'.
        model: Optional model name override.
        client: Optional pre-configured genai.Client (useful for testing).

    Returns:
        A validated Beat instance.

    Raises:
        ValueError: If API key is missing or prompt is invalid.
        RuntimeError: If generation fails after retry.
    """
    opts = options or {}
    bars = int(opts.get("bars", 8))
    model_name = model or opts.get("model") or config.DEFAULT_MODEL
    temperature = float(opts.get("temperature", 0.7))
    api_key = opts.get("api_key")

    genai_client = client or get_client(api_key=api_key)

    # Initial generation attempt
    initial_prompt = prompts.generation_prompt(user_prompt, bars=bars)
    logger.info("Calling Gemini (%s) for initial beat generation...", model_name)
    raw_response = _call_model(
        genai_client,
        model_name=model_name,
        prompt=initial_prompt,
        temperature=temperature,
    )

    beat, errors = parse_and_validate(raw_response)

    # If parsing or schema validation failed, retry once with errors fed back
    if beat is None:
        logger.warning(
            "Initial beat generation produced invalid output: %s. Retrying once...",
            errors,
        )
        retry_prompt_text = prompts.retry_prompt(
            original_prompt=user_prompt,
            previous_output=raw_response,
            errors=errors,
        )
        retry_response = _call_model(
            genai_client,
            model_name=model_name,
            prompt=retry_prompt_text,
            temperature=temperature,
        )
        beat, retry_errors = parse_and_validate(retry_response)
        if beat is None:
            raise RuntimeError(
                f"Failed to generate valid beat after retry. Errors: {retry_errors}"
            )
        errors = retry_errors

    # Attach validation warnings as an attribute for visibility
    setattr(beat, "_validation_warnings", errors)
    return beat


def tweak_beat(
    current_beat: Beat,
    instruction: str,
    options: dict[str, Any] | None = None,
    model: str | None = None,
    client: genai.Client | None = None,
) -> Beat:
    """Tweak an existing Beat according to an instruction with validation & retry.

    Args:
        current_beat: Existing Beat instance to modify.
        instruction: Natural language instruction (e.g. "busier hats", "transpose to F minor").
        options: Dict with optional keys: 'temperature', 'model', 'api_key'.
        model: Optional model name override.
        client: Optional pre-configured genai.Client.

    Returns:
        An updated, validated Beat instance.
    """
    opts = options or {}
    model_name = model or opts.get("model") or config.DEFAULT_MODEL
    # Tweaks benefit from lower temperature to preserve unmentioned tracks/settings
    temperature = float(opts.get("temperature", 0.4))
    api_key = opts.get("api_key")

    genai_client = client or get_client(api_key=api_key)

    prompt = prompts.tweak_prompt(
        current_beat.model_dump_json(indent=2),
        instruction,
    )
    logger.info("Calling Gemini (%s) for beat tweak...", model_name)
    raw_response = _call_model(
        genai_client,
        model_name=model_name,
        prompt=prompt,
        temperature=temperature,
    )

    beat, errors = parse_and_validate(raw_response)
    if beat is None:
        logger.warning(
            "Beat tweak produced invalid output: %s. Retrying once...", errors
        )
        retry_prompt_text = prompts.retry_prompt(
            original_prompt=instruction,
            previous_output=raw_response,
            errors=errors,
        )
        retry_response = _call_model(
            genai_client,
            model_name=model_name,
            prompt=retry_prompt_text,
            temperature=temperature,
        )
        beat, retry_errors = parse_and_validate(retry_response)
        if beat is None:
            raise RuntimeError(
                f"Failed to tweak beat after retry. Errors: {retry_errors}"
            )
        errors = retry_errors

    setattr(beat, "_validation_warnings", errors)
    return beat

