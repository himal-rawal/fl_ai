"""FastAPI web server for Beatmaker Studio.

Exposes REST APIs for beat generation, tweaking, version inspection,
MIDI downloads, and FL Studio desktop launching. Also serves the
static web application frontend.
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import re
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from beatmaker import config
from beatmaker.cli import get_latest_version, get_next_version, slugify
from beatmaker.fl_launcher import open_in_fl
from beatmaker.llm import generate_beat, tweak_beat
from beatmaker.midi_export import export_midi
from beatmaker.schema import Beat

logger = logging.getLogger(__name__)

BASE_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="Beatmaker Web Studio",
    description="AI Beat Maker for FL Studio - Web Interface and API",
    version="0.1.0",
)

# Enable CORS for local development flexibility
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Beat prompt description")
    bars: int = Field(default=8, ge=1, le=32, description="Number of bars")
    model: str | None = Field(default=None, description="Optional model override")


class TweakRequest(BaseModel):
    slug: str = Field(..., description="Beat slug identifier")
    instruction: str = Field(..., min_length=1, description="Tweak instructions")
    version: int | None = Field(default=None, description="Base version to tweak from")
    model: str | None = Field(default=None, description="Optional model override")


@app.get("/api/health")
def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "app": "flai-beatmaker"}


@app.get("/api/config")
def get_system_config() -> dict[str, Any]:
    """Return system capabilities and configuration."""
    detected_fl = config.FL_STUDIO_PATH or config.detect_fl_studio_path()
    fl_exists = bool(detected_fl and os.path.exists(detected_fl))
    has_api_key = bool(config.GEMINI_API_KEY)

    return {
        "fl_studio_detected": fl_exists,
        "fl_studio_path": detected_fl if fl_exists else None,
        "default_model": config.DEFAULT_MODEL,
        "outputs_dir": str(config.OUTPUTS_DIR),
        "has_api_key": has_api_key,
    }


@app.get("/api/beats")
def list_beats() -> list[dict[str, Any]]:
    """List all generated beats in the outputs directory."""
    outputs_dir = config.OUTPUTS_DIR
    if not outputs_dir.exists():
        return []

    beats_list: list[dict[str, Any]] = []

    for item in sorted(outputs_dir.iterdir()):
        if not item.is_dir():
            continue

        slug = item.name
        versions: list[int] = []
        latest_file: pathlib.Path | None = None
        latest_v = 0

        for json_file in item.glob("v*.json"):
            match = re.match(r"^v(\d+)\.json$", json_file.name)
            if match:
                v = int(match.group(1))
                versions.append(v)
                if v > latest_v:
                    latest_v = v
                    latest_file = json_file

        if not versions or not latest_file:
            continue

        versions.sort()

        # Read summary from latest version
        try:
            data = json.loads(latest_file.read_text(encoding="utf-8"))
            title = data.get("title", slug)
            bpm = data.get("bpm")
            key = data.get("key")
            scale = data.get("scale")
            genre = data.get("genre")
            bars = data.get("bars", 8)
            tracks_count = len(data.get("tracks", []))
        except Exception:
            title = slug
            bpm = None
            key = None
            scale = None
            genre = None
            bars = 8
            tracks_count = 0

        beats_list.append(
            {
                "slug": slug,
                "title": title,
                "bpm": bpm,
                "key": key,
                "scale": scale,
                "genre": genre,
                "bars": bars,
                "tracks_count": tracks_count,
                "latest_version": latest_v,
                "versions": versions,
                "updated_at": latest_file.stat().st_mtime,
            }
        )

    # Sort most recently modified first
    beats_list.sort(key=lambda x: x["updated_at"], reverse=True)
    return beats_list


@app.get("/api/beats/{slug}/{version}")
def get_beat(slug: str, version: int) -> dict[str, Any]:
    """Retrieve full Beat JSON for a given slug and version."""
    json_path = config.OUTPUTS_DIR / slug / f"v{version}.json"
    if not json_path.exists():
        raise HTTPException(
            status_code=404, detail=f"Beat version not found: {slug} v{version}"
        )

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        # Validate through Beat schema to ensure consistency
        beat = Beat.model_validate(data)
        result = beat.model_dump()
        result["_slug"] = slug
        result["_version"] = version
        result["_has_midi"] = (config.OUTPUTS_DIR / slug / f"v{version}.mid").exists()
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read beat: {exc}")


@app.get("/api/beats/{slug}/{version}/midi")
def download_midi(slug: str, version: int) -> FileResponse:
    """Download the generated .mid file."""
    mid_path = config.OUTPUTS_DIR / slug / f"v{version}.mid"
    if not mid_path.exists():
        raise HTTPException(
            status_code=404, detail=f"MIDI file not found for {slug} v{version}"
        )

    return FileResponse(
        path=mid_path,
        media_type="audio/midi",
        filename=f"{slug}_v{version}.mid",
    )


@app.post("/api/beats/{slug}/{version}/open")
def launch_fl_studio(slug: str, version: int) -> dict[str, Any]:
    """Open the beat's MIDI file in FL Studio or fallback reveal."""
    mid_path = config.OUTPUTS_DIR / slug / f"v{version}.mid"
    if not mid_path.exists():
        raise HTTPException(
            status_code=404, detail=f"MIDI file not found for {slug} v{version}"
        )

    try:
        launched = open_in_fl(mid_path)
        return {
            "success": True,
            "fl_studio_launched": launched,
            "message": "Opened in FL Studio" if launched else "Revealed folder for drag & drop",
            "path": str(mid_path),
        }
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Failed to launch FL Studio: {exc}"
        )


@app.post("/api/generate")
def api_generate(req: GenerateRequest) -> dict[str, Any]:
    """Generate a new beat and export JSON and MIDI."""
    try:
        options = {"bars": req.bars}
        beat = generate_beat(req.prompt, options=options, model=req.model)
    except Exception as exc:
        logger.exception("Beat generation failed")
        raise HTTPException(status_code=500, detail=str(exc))

    slug = slugify(beat.title)
    dest_dir = config.OUTPUTS_DIR / slug
    dest_dir.mkdir(parents=True, exist_ok=True)

    version = get_next_version(dest_dir)
    json_path = dest_dir / f"v{version}.json"
    mid_path = dest_dir / f"v{version}.mid"

    try:
        json_path.write_text(beat.model_dump_json(indent=2), encoding="utf-8")
        export_midi(beat, mid_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save output files: {exc}")

    warnings = getattr(beat, "_validation_warnings", [])

    result = beat.model_dump()
    result["_slug"] = slug
    result["_version"] = version
    result["_warnings"] = warnings
    result["_has_midi"] = True
    return result


@app.post("/api/tweak")
def api_tweak(req: TweakRequest) -> dict[str, Any]:
    """Tweak an existing beat and export next version."""
    slug_dir = config.OUTPUTS_DIR / req.slug
    if not slug_dir.exists():
        raise HTTPException(status_code=404, detail=f"Beat directory not found: {req.slug}")

    base_version = req.version or get_latest_version(slug_dir)
    if base_version == 0:
        raise HTTPException(
            status_code=404, detail=f"No existing versions found for {req.slug}"
        )

    source_json = slug_dir / f"v{base_version}.json"
    if not source_json.exists():
        raise HTTPException(
            status_code=404, detail=f"Base version file not found: {source_json}"
        )

    try:
        data = json.loads(source_json.read_text(encoding="utf-8"))
        current_beat = Beat.model_validate(data)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Failed to load base beat: {exc}"
        )

    try:
        updated_beat = tweak_beat(current_beat, req.instruction, model=req.model)
    except Exception as exc:
        logger.exception("Beat tweak failed")
        raise HTTPException(status_code=500, detail=str(exc))

    next_v = get_next_version(slug_dir)
    dest_json = slug_dir / f"v{next_v}.json"
    dest_mid = slug_dir / f"v{next_v}.mid"

    try:
        dest_json.write_text(updated_beat.model_dump_json(indent=2), encoding="utf-8")
        export_midi(updated_beat, dest_mid)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Failed to save tweaked files: {exc}"
        )

    warnings = getattr(updated_beat, "_validation_warnings", [])
    result = updated_beat.model_dump()
    result["_slug"] = req.slug
    result["_version"] = next_v
    result["_warnings"] = warnings
    result["_has_midi"] = True
    return result


# Mount static directory for frontend assets
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_spa() -> FileResponse:
    """Serve the single page application HTML."""
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Web Studio frontend not found")
    return FileResponse(index_file)
