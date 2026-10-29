"""Tests for beatmaker.web FastAPI application and REST endpoints."""

from __future__ import annotations

import json
import pathlib
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from beatmaker import config
from beatmaker.cli import app as cli_app
from beatmaker.schema import Beat
from beatmaker.web.server import app

client = TestClient(app)
cli_runner = CliRunner()

FIXTURE_PATH = (
    pathlib.Path(__file__).resolve().parent / "fixtures" / "trap_140.json"
)


@pytest.fixture
def sample_beat() -> Beat:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return Beat.model_validate(data)


@pytest.fixture
def mock_outputs(tmp_path: pathlib.Path, sample_beat: Beat, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)
    slug_dir = tmp_path / "test-trap-beat"
    slug_dir.mkdir(parents=True, exist_ok=True)

    json_path = slug_dir / "v1.json"
    json_path.write_text(sample_beat.model_dump_json(indent=2), encoding="utf-8")

    mid_path = slug_dir / "v1.mid"
    mid_path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0")

    return tmp_path


class TestWebAPI:
    def test_health(self):
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "app": "flai-beatmaker"}

    def test_spa_index(self):
        response = client.get("/")
        assert response.status_code == 200
        assert "FLAI BEATMAKER" in response.text
        assert "AI Beat Maker for FL Studio" in response.text

    def test_config(self):
        response = client.get("/api/config")
        assert response.status_code == 200
        data = response.json()
        assert "fl_studio_detected" in data
        assert "default_model" in data
        assert "outputs_dir" in data

    def test_list_beats(self, mock_outputs: pathlib.Path):
        response = client.get("/api/beats")
        assert response.status_code == 200
        beats = response.json()
        assert len(beats) == 1
        assert beats[0]["slug"] == "test-trap-beat"
        assert beats[0]["latest_version"] == 1
        assert beats[0]["versions"] == [1]

    def test_get_beat_success(self, mock_outputs: pathlib.Path):
        response = client.get("/api/beats/test-trap-beat/1")
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Dark Resonance"
        assert data["bpm"] == 140
        assert data["_has_midi"] is True

    def test_get_beat_not_found(self, mock_outputs: pathlib.Path):
        response = client.get("/api/beats/non-existent/1")
        assert response.status_code == 404

    def test_download_midi(self, mock_outputs: pathlib.Path):
        response = client.get("/api/beats/test-trap-beat/1/midi")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("audio/midi")
        assert response.content.startswith(b"MThd")

    def test_download_midi_not_found(self, mock_outputs: pathlib.Path):
        response = client.get("/api/beats/test-trap-beat/99/midi")
        assert response.status_code == 404

    def test_open_fl_studio_endpoint(self, mock_outputs: pathlib.Path):
        with patch("beatmaker.web.server.open_in_fl", return_value=True) as mock_open:
            response = client.post("/api/beats/test-trap-beat/1/open")
            assert response.status_code == 200
            assert response.json()["fl_studio_launched"] is True
            mock_open.assert_called_once()

    def test_api_generate(self, tmp_path: pathlib.Path, sample_beat: Beat, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(config, "OUTPUTS_DIR", tmp_path)

        with patch("beatmaker.web.server.generate_beat", return_value=sample_beat):
            with patch("beatmaker.web.server.export_midi") as mock_export:
                response = client.post(
                    "/api/generate",
                    json={"prompt": "140 trap", "bars": 8},
                )
                assert response.status_code == 200
                data = response.json()
                assert data["_slug"] == "dark-resonance"
                assert data["_version"] == 1
                mock_export.assert_called_once()

    def test_api_tweak(self, mock_outputs: pathlib.Path, sample_beat: Beat):
        tweaked_beat = sample_beat.model_copy(update={"title": "Atlanta Trap 140 Tweaked", "bpm": 142})

        with patch("beatmaker.web.server.tweak_beat", return_value=tweaked_beat):
            with patch("beatmaker.web.server.export_midi"):
                response = client.post(
                    "/api/tweak",
                    json={
                        "slug": "test-trap-beat",
                        "version": 1,
                        "instruction": "make it 142 bpm",
                    },
                )
                assert response.status_code == 200
                data = response.json()
                assert data["_version"] == 2
                assert data["bpm"] == 142

    def test_cli_serve_help(self):
        result = cli_runner.invoke(cli_app, ["serve", "--help"])
        assert result.exit_code == 0
        assert "Launch the Beatmaker Web Studio" in result.output
        assert "--port" in result.output
        assert "--host" in result.output
