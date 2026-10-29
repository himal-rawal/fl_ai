"""Tests for beatmaker.cli using Typer CliRunner."""

from __future__ import annotations

import json
import pathlib
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from beatmaker.cli import app, get_next_version, slugify
from beatmaker.schema import Beat

runner = CliRunner()
FIXTURE_PATH = pathlib.Path(__file__).parent / "fixtures" / "trap_140.json"


@pytest.fixture
def sample_beat() -> Beat:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return Beat.model_validate(data)


# ---------------------------------------------------------------------------
# Helper tests
# ---------------------------------------------------------------------------


class TestCliHelpers:
    def test_slugify(self):
        assert slugify("Dark Resonance") == "dark-resonance"
        assert slugify("808 & Chill (Vibes!)") == "808-chill-vibes"
        assert slugify("---") == "beat"

    def test_get_next_version_empty_dir(self, tmp_path):
        slug_dir = tmp_path / "test-slug"
        assert get_next_version(slug_dir) == 1

    def test_get_next_version_increment(self, tmp_path):
        slug_dir = tmp_path / "test-slug"
        slug_dir.mkdir(parents=True)
        (slug_dir / "v1.json").write_text("{}")
        assert get_next_version(slug_dir) == 2
        (slug_dir / "v2.json").write_text("{}")
        assert get_next_version(slug_dir) == 3


# ---------------------------------------------------------------------------
# Command tests
# ---------------------------------------------------------------------------


class TestCliGenerate:
    def test_generate_help(self):
        result = runner.invoke(app, ["generate", "--help"])
        assert result.exit_code == 0
        assert "Generate a new beat" in result.output

    def test_generate_creates_files(self, tmp_path, sample_beat):
        with patch("beatmaker.cli.generate_beat", return_value=sample_beat) as mock_gen:
            result = runner.invoke(
                app,
                [
                    "generate",
                    "dark trap beat with rolling hats",
                    "--bars",
                    "8",
                    "--output-dir",
                    str(tmp_path),
                ],
            )
            assert result.exit_code == 0
            mock_gen.assert_called_once()

            slug_dir = tmp_path / "dark-resonance"
            assert slug_dir.exists()

            v1_json = slug_dir / "v1.json"
            v1_mid = slug_dir / "v1.mid"

            assert v1_json.exists()
            assert v1_mid.exists()
            assert v1_mid.stat().st_size > 0

            # Verify saved JSON
            saved_data = json.loads(v1_json.read_text(encoding="utf-8"))
            assert saved_data["title"] == "Dark Resonance"
            assert saved_data["bpm"] == 140

    def test_generate_versioning(self, tmp_path, sample_beat):
        with patch("beatmaker.cli.generate_beat", return_value=sample_beat):
            # First generation -> v1
            r1 = runner.invoke(
                app,
                ["generate", "dark trap", "--output-dir", str(tmp_path)],
            )
            assert r1.exit_code == 0
            slug_dir = tmp_path / "dark-resonance"
            assert (slug_dir / "v1.json").exists()

            # Second generation -> v2
            r2 = runner.invoke(
                app,
                ["generate", "dark trap again", "--output-dir", str(tmp_path)],
            )
            assert r2.exit_code == 0
            assert (slug_dir / "v2.json").exists()
            assert (slug_dir / "v2.mid").exists()

    def test_generate_error_exit(self, tmp_path):
        with patch("beatmaker.cli.generate_beat", side_effect=RuntimeError("API failure")):
            result = runner.invoke(
                app,
                ["generate", "broken beat", "--output-dir", str(tmp_path)],
            )
            assert result.exit_code == 1
            assert "Generation error" in result.output
