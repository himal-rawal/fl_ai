"""Configuration settings for Beatmaker.

Reads settings from environment variables and optional .env file.
"""

from __future__ import annotations

import os
import pathlib
import sys

# Attempt to load .env if available
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Project paths
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
OUTPUTS_DIR = pathlib.Path(
    os.getenv("BEATMAKER_OUTPUT_DIR", str(PROJECT_ROOT / "outputs"))
)

# API Keys (prefer GEMINI_API_KEY / GOOGLE_API_KEY; fallback to ANTHROPIC_API_KEY if specified)
GEMINI_API_KEY = (
    os.getenv("GEMINI_API_KEY")
    or os.getenv("GOOGLE_API_KEY")
    or os.getenv("ANTHROPIC_API_KEY")
    or ""
)

# Default model name
DEFAULT_MODEL = os.getenv("BEATMAKER_MODEL", "gemini-2.5-flash")

# FL Studio executable path detection
def detect_fl_studio_path() -> str:
    """Detect default FL Studio path based on OS, or return env var."""
    from_env = os.getenv("FL_STUDIO_PATH")
    if from_env and os.path.exists(from_env):
        return from_env

    import glob

    if sys.platform == "darwin":
        matches = sorted(glob.glob("/Applications/FL Studio*.app"), reverse=True)
        if matches:
            return matches[0]
        if os.path.exists("/Applications/FL Studio.app"):
            return "/Applications/FL Studio.app"
    elif sys.platform.startswith("win"):
        # Check standard 64-bit and 32-bit program files
        win_globs = [
            r"C:\Program Files\Image-Line\FL Studio *\FL64.exe",
            r"C:\Program Files (x86)\Image-Line\FL Studio *\FL64.exe",
            r"C:\Program Files\Image-Line\FL Studio *\FL.exe",
        ]
        for pattern in win_globs:
            matches = sorted(glob.glob(pattern), reverse=True)
            if matches:
                return matches[0]

    return from_env or ""


FL_STUDIO_PATH = detect_fl_studio_path()
