"""Tests for beatmaker.fl_launcher and CLI open integration."""

from __future__ import annotations

import pathlib
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from beatmaker.cli import app
from beatmaker.fl_launcher import open_in_fl
from beatmaker.schema import Beat

runner = CliRunner()


@pytest.fixture
def dummy_midi(tmp_path: pathlib.Path) -> pathlib.Path:
    mid = tmp_path / "test_track.mid"
    mid.write_bytes(b"MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0")
    return mid


# ---------------------------------------------------------------------------
# fl_launcher unit tests
# ---------------------------------------------------------------------------


class TestFlLauncher:
    def test_file_not_found_raises(self, tmp_path: pathlib.Path):
        non_existent = tmp_path / "does_not_exist.mid"
        with pytest.raises(FileNotFoundError):
            open_in_fl(non_existent)

    def test_launch_mac_success(self, dummy_midi: pathlib.Path, tmp_path: pathlib.Path):
        fake_fl = tmp_path / "FL Studio 2026.app"
        fake_fl.mkdir()

        mock_launcher = MagicMock()
        with patch("sys.platform", "darwin"):
            launched = open_in_fl(
                dummy_midi,
                fl_path=str(fake_fl),
                launcher_fn=mock_launcher,
            )

        assert launched is True
        mock_launcher.assert_called_once_with(["open", "-a", str(fake_fl), str(dummy_midi.resolve())])

    def test_launch_windows_success(self, dummy_midi: pathlib.Path, tmp_path: pathlib.Path):
        fake_fl = tmp_path / "FL64.exe"
        fake_fl.write_text("dummy exe")

        mock_launcher = MagicMock()
        with patch("sys.platform", "win32"):
            launched = open_in_fl(
                dummy_midi,
                fl_path=str(fake_fl),
                launcher_fn=mock_launcher,
            )

        assert launched is True
        mock_launcher.assert_called_once_with([str(fake_fl), str(dummy_midi.resolve())])

    def test_launch_fallback_mac(self, dummy_midi: pathlib.Path):
        mock_launcher = MagicMock()
        with patch("beatmaker.config.FL_STUDIO_PATH", ""), \
             patch("beatmaker.config.detect_fl_studio_path", return_value=""), \
             patch("sys.platform", "darwin"):
            launched = open_in_fl(
                dummy_midi,
                fl_path=None,
                launcher_fn=mock_launcher,
            )

        assert launched is False
        mock_launcher.assert_called_once_with(["open", "-R", str(dummy_midi.resolve())])

    def test_launch_fallback_windows(self, dummy_midi: pathlib.Path):
        mock_launcher = MagicMock()
        with patch("beatmaker.config.FL_STUDIO_PATH", ""), \
             patch("beatmaker.config.detect_fl_studio_path", return_value=""), \
             patch("sys.platform", "win32"):
            launched = open_in_fl(
                dummy_midi,
                fl_path=None,
                launcher_fn=mock_launcher,
            )

        assert launched is False
        mock_launcher.assert_called_once_with(["explorer.exe", f"/select,{dummy_midi.resolve()}"])


# ---------------------------------------------------------------------------
# CLI integration tests
# ---------------------------------------------------------------------------


class TestCliOpen:
    def test_cli_open_command(self, dummy_midi: pathlib.Path):
        with patch("beatmaker.fl_launcher.open_in_fl", return_value=True) as mock_open:
            result = runner.invoke(app, ["open", str(dummy_midi)])
            assert result.exit_code == 0
            mock_open.assert_called_once()

    def test_cli_open_missing_file_exits_1(self, tmp_path: pathlib.Path):
        missing = tmp_path / "missing.mid"
        result = runner.invoke(app, ["open", str(missing)])
        assert result.exit_code == 1
        assert "Error opening MIDI file" in result.output

    def test_cli_generate_with_open_flag(self, tmp_path: pathlib.Path):
        import json
        fixture = pathlib.Path(__file__).parent / "fixtures" / "trap_140.json"
        beat = Beat.model_validate(json.loads(fixture.read_text()))

        with patch("beatmaker.cli.generate_beat", return_value=beat), \
             patch("beatmaker.fl_launcher.open_in_fl") as mock_open:
            result = runner.invoke(
                app,
                [
                    "generate",
                    "trap beat",
                    "--bars",
                    "8",
                    "--open",
                    "--output-dir",
                    str(tmp_path),
                ],
            )
            assert result.exit_code == 0
            mock_open.assert_called_once()
            called_path = mock_open.call_args[0][0]
            assert called_path.name == "v1.mid"
