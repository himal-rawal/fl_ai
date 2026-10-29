"""Unit and integration tests for LLM generation in beatmaker.llm."""

from __future__ import annotations

import json
import os
import pathlib
from unittest.mock import MagicMock

import pytest

from beatmaker.llm import (
    extract_json_string,
    generate_beat,
    parse_and_validate,
)
from beatmaker.schema import Beat

FIXTURE_PATH = pathlib.Path(__file__).parent / "fixtures" / "trap_140.json"


@pytest.fixture
def sample_beat_json() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# JSON extraction tests
# ---------------------------------------------------------------------------


class TestJsonExtraction:
    def test_extract_clean_json(self):
        raw = '{"title": "Test Beat", "bpm": 120}'
        assert extract_json_string(raw) == raw

    def test_extract_markdown_fenced_json(self):
        raw = '```json\n{"title": "Test Beat", "bpm": 120}\n```'
        assert extract_json_string(raw) == '{"title": "Test Beat", "bpm": 120}'

    def test_extract_markdown_generic_fence(self):
        raw = '```\n{"title": "Test Beat"}\n```'
        assert extract_json_string(raw) == '{"title": "Test Beat"}'

    def test_extract_with_surrounding_commentary(self):
        raw = 'Here is the beat:\n{"title": "Test Beat", "bpm": 120}\nHope you enjoy!'
        assert extract_json_string(raw) == '{"title": "Test Beat", "bpm": 120}'


# ---------------------------------------------------------------------------
# Parse and validate tests
# ---------------------------------------------------------------------------


class TestParseAndValidate:
    def test_parse_valid_fixture(self, sample_beat_json):
        beat, warnings = parse_and_validate(sample_beat_json)
        assert beat is not None
        assert beat.title == "Dark Resonance"
        assert warnings == []

    def test_parse_invalid_json(self):
        beat, errors = parse_and_validate("{not: valid, json")
        assert beat is None
        assert any("JSONDecodeError" in e for e in errors)

    def test_parse_schema_error(self):
        invalid_data = json.dumps({"title": "Incomplete"})
        beat, errors = parse_and_validate(invalid_data)
        assert beat is None
        assert len(errors) > 0


# ---------------------------------------------------------------------------
# Mock LLM generation tests
# ---------------------------------------------------------------------------


class TestGenerateBeatMock:
    def test_generate_beat_success(self, sample_beat_json):
        mock_response = MagicMock()
        mock_response.text = sample_beat_json

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        beat = generate_beat(
            "dark trap beat",
            options={"bars": 8, "model": "gemini-2.5-flash"},
            client=mock_client,
        )

        assert isinstance(beat, Beat)
        assert beat.title == "Dark Resonance"
        assert beat.bpm == 140
        assert mock_client.models.generate_content.call_count == 1

    def test_generate_beat_retry_on_broken_json(self, sample_beat_json):
        # 1st call fails, 2nd call succeeds
        resp1 = MagicMock()
        resp1.text = "Error: output was cut off before closing brace {"
        resp2 = MagicMock()
        resp2.text = sample_beat_json

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2]

        beat = generate_beat(
            "dark trap beat",
            options={"bars": 8},
            client=mock_client,
        )

        assert beat is not None
        assert beat.title == "Dark Resonance"
        assert mock_client.models.generate_content.call_count == 2

    def test_generate_beat_retry_on_schema_error(self, sample_beat_json):
        # 1st call returns JSON missing required fields
        resp1 = MagicMock()
        resp1.text = json.dumps({"title": "No tracks or drums"})
        resp2 = MagicMock()
        resp2.text = sample_beat_json

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2]

        beat = generate_beat(
            "dark trap beat",
            options={"bars": 8},
            client=mock_client,
        )

        assert beat is not None
        assert mock_client.models.generate_content.call_count == 2
        # Check that second call prompt contained error details
        second_call_prompt = mock_client.models.generate_content.call_args_list[1].kwargs["contents"]
        assert "failed validation" in second_call_prompt

    def test_generate_beat_fails_after_retry(self):
        resp1 = MagicMock()
        resp1.text = "invalid json 1"
        resp2 = MagicMock()
        resp2.text = "invalid json 2"

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2]

        with pytest.raises(RuntimeError, match="Failed to generate valid beat after retry"):
            generate_beat(
                "fail beat",
                options={"bars": 8},
                client=mock_client,
            )

        assert mock_client.models.generate_content.call_count == 2

    def test_configurable_model_name(self, sample_beat_json):
        mock_response = MagicMock()
        mock_response.text = sample_beat_json

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        generate_beat(
            "test beat",
            model="custom-gemini-model-pro",
            client=mock_client,
        )

        call_kwargs = mock_client.models.generate_content.call_args.kwargs
        assert call_kwargs["model"] == "custom-gemini-model-pro"


# ---------------------------------------------------------------------------
# Optional live test behind env flag
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.getenv("RUN_LIVE_TESTS"),
    reason="Live tests disabled. Run with RUN_LIVE_TESTS=1 and GEMINI_API_KEY set.",
)
def test_live_gemini_generation():
    """Optional live test hitting Gemini API."""
    beat = generate_beat("minimal lofi hip hop beat", options={"bars": 4})
    assert isinstance(beat, Beat)
    assert beat.bars == 4
    assert len(beat.tracks) > 0
    assert len(beat.drums.arrangement) == 4
