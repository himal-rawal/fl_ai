"""FL Studio launcher module.

Opens .mid files in FL Studio on macOS/Windows, or falls back to revealing
the containing folder with manual drag-and-drop instructions.
"""

from __future__ import annotations

import logging
import os
import pathlib
import subprocess
import sys
from typing import Any, Callable

from rich.console import Console

from beatmaker import config

logger = logging.getLogger(__name__)
console = Console()


def _fallback_reveal_folder(
    mid_path: pathlib.Path,
    launcher_fn: Callable[..., Any] = subprocess.Popen,
) -> None:
    """Reveal the file in system file manager and print instructions."""
    console.print(
        "[yellow]FL Studio executable was not detected on your system.[/yellow]"
    )
    console.print(
        f"[dim]To configure, set FL_STUDIO_PATH in your environment or .env file.[/dim]\n"
    )

    # Open folder or reveal file
    try:
        if sys.platform == "darwin":
            launcher_fn(["open", "-R", str(mid_path)])
        elif sys.platform.startswith("win"):
            launcher_fn(["explorer.exe", f"/select,{mid_path}"])
        else:
            launcher_fn(["xdg-open", str(mid_path.parent)])
    except Exception as exc:
        logger.debug("Failed to reveal folder: %s", exc)

    console.print("[bold cyan]Instructions to load into FL Studio:[/bold cyan]")
    console.print("  1. Launch FL Studio manually.")
    console.print(f"  2. Drag and drop [bold]{mid_path.name}[/bold] into the Channel Rack or Playlist.")
    console.print("  3. FL Studio will automatically map channels to separate instrument tracks.")


def open_in_fl(
    mid_path: str | pathlib.Path,
    fl_path: str | None = None,
    launcher_fn: Callable[..., Any] = subprocess.Popen,
) -> bool:
    """Open a .mid file in FL Studio.

    Args:
        mid_path: Path to the .mid file.
        fl_path: Optional explicit FL Studio executable / app path.
        launcher_fn: Subprocess launcher function (default subprocess.Popen).

    Returns:
        True if FL Studio was launched, False if fallback folder reveal was used.

    Raises:
        FileNotFoundError: If mid_path does not exist.
    """
    path = pathlib.Path(mid_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"MIDI file not found: {path}")

    executable = fl_path or config.FL_STUDIO_PATH or config.detect_fl_studio_path()

    if executable and os.path.exists(executable):
        console.print(f"[bold green]Opening {path.name} in FL Studio...[/bold green]")
        console.print(f"[dim]Executable: {executable}[/dim]")

        if sys.platform == "darwin":
            # On macOS, .app bundles should be opened using `open -a`
            launcher_fn(["open", "-a", executable, str(path)])
        else:
            launcher_fn([executable, str(path)])
        return True

    # Fallback when FL Studio is not found
    _fallback_reveal_folder(path, launcher_fn=launcher_fn)
    return False
