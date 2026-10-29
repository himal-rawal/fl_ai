"""Command line interface for Beatmaker.

Commands:
    generate: Generate a beat from text prompt and export JSON + MIDI.
    open: Open a beat MIDI file in FL Studio (Phase 3).
    tweak: Modify an existing beat with AI instruction (Phase 4).
    import-back: Import FL Studio MIDI back to Beat JSON (Phase 4).
    doctor: Check setup, API keys, and paths (Phase 5).
"""

from __future__ import annotations

import json
import pathlib
import re
from typing import Annotated

import typer
from rich.console import Console

from beatmaker import config
from beatmaker.llm import generate_beat, tweak_beat
from beatmaker.midi_export import export_midi
from beatmaker.schema import Beat

app = typer.Typer(
    name="beatmaker",
    help="AI Beat Maker for FL Studio - Generate beats from natural language.",
    add_completion=False,
)
console = Console()


def slugify(title: str) -> str:
    """Convert a title to a filesystem-friendly slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "beat"


def get_next_version(slug_dir: pathlib.Path) -> int:
    """Determine the next version number (v1, v2, ...) for a slug directory."""
    if not slug_dir.exists():
        return 1

    max_v = 0
    for file in slug_dir.glob("v*.json"):
        match = re.match(r"^v(\d+)\.json$", file.name)
        if match:
            max_v = max(max_v, int(match.group(1)))
    return max_v + 1


def get_latest_version(slug_dir: pathlib.Path) -> int:
    """Determine the latest existing version number for a slug directory."""
    if not slug_dir.exists():
        return 0

    max_v = 0
    for file in slug_dir.glob("v*.json"):
        match = re.match(r"^v(\d+)\.json$", file.name)
        if match:
            max_v = max(max_v, int(match.group(1)))
    return max_v


@app.command()
def generate(
    prompt: Annotated[
        str,
        typer.Argument(help="Natural language prompt describing the beat"),
    ],
    bars: Annotated[
        int,
        typer.Option("--bars", "-b", min=1, max=32, help="Number of bars to generate"),
    ] = 8,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Gemini model name override"),
    ] = None,
    output_dir: Annotated[
        pathlib.Path,
        typer.Option("--output-dir", "-o", help="Root outputs directory"),
    ] = config.OUTPUTS_DIR,
    open_fl: Annotated[
        bool,
        typer.Option("--open", help="Open exported MIDI in FL Studio (Phase 3)"),
    ] = False,
) -> None:
    """Generate a new beat using AI and save as JSON and multi-track MIDI."""
    console.print(f"[bold cyan]Generating {bars}-bar beat:[/bold cyan] [italic]\"{prompt}\"[/italic]")

    try:
        options = {"bars": bars}
        beat = generate_beat(prompt, options=options, model=model)
    except Exception as exc:
        console.print(f"[bold red]Generation error:[/bold red] {exc}")
        raise typer.Exit(code=1)

    slug = slugify(beat.title)
    dest_dir = output_dir / slug
    dest_dir.mkdir(parents=True, exist_ok=True)

    version = get_next_version(dest_dir)
    json_path = dest_dir / f"v{version}.json"
    mid_path = dest_dir / f"v{version}.mid"

    # Save JSON
    json_path.write_text(beat.model_dump_json(indent=2), encoding="utf-8")

    # Export MIDI
    export_midi(beat, mid_path)

    # Display results
    console.print(f"[bold green]✓ Successfully generated v{version}![/bold green]")
    console.print(f"  [bold]Title:[/bold] {beat.title} ({beat.genre or 'unknown'})")
    console.print(f"  [bold]BPM:[/bold] {beat.bpm} | [bold]Key:[/bold] {beat.key} {beat.scale} | [bold]Bars:[/bold] {beat.bars}")
    console.print(f"  [bold]Tracks ({len(beat.tracks)}):[/bold] {', '.join(t.name for t in beat.tracks)}")
    console.print(f"  [bold]Drum Patterns:[/bold] {', '.join(beat.drums.patterns.keys())}")
    console.print(f"  [bold]Saved JSON:[/bold] {json_path}")
    console.print(f"  [bold]Saved MIDI:[/bold] {mid_path}")

    # Display any auto-fix warnings
    warnings = getattr(beat, "_validation_warnings", [])
    if warnings:
        console.print("[yellow]Auto-fix adjustments applied:[/yellow]")
        for w in warnings:
            console.print(f"  [dim yellow]• {w}[/dim yellow]")

    if open_fl:
        from beatmaker.fl_launcher import open_in_fl

        open_in_fl(mid_path)


@app.command(name="open")
def open_beat(
    midi_path: Annotated[
        pathlib.Path,
        typer.Argument(help="Path to .mid file to open in FL Studio"),
    ],
) -> None:
    """Open an exported .mid file in FL Studio."""
    from beatmaker.fl_launcher import open_in_fl

    try:
        open_in_fl(midi_path)
    except Exception as exc:
        console.print(f"[bold red]Error opening MIDI file:[/bold red] {exc}")
        raise typer.Exit(code=1)


@app.command()
def tweak(
    slug: Annotated[str, typer.Argument(help="Beat slug name in outputs/")],
    instruction: Annotated[str, typer.Argument(help="AI tweak instruction")],
    version: Annotated[
        int | None,
        typer.Option("--version", "-v", help="Base version number to tweak (defaults to latest)"),
    ] = None,
    output_dir: Annotated[
        pathlib.Path,
        typer.Option("--output-dir", "-o", help="Root outputs directory"),
    ] = config.OUTPUTS_DIR,
    open_fl: Annotated[
        bool,
        typer.Option("--open", help="Open exported MIDI in FL Studio"),
    ] = False,
) -> None:
    """Tweak an existing beat with an AI instruction and export next version."""
    slug_dir = output_dir / slug
    if not slug_dir.exists():
        console.print(f"[bold red]Error:[/bold red] Beat directory not found: {slug_dir}")
        raise typer.Exit(code=1)

    base_version = version or get_latest_version(slug_dir)
    if base_version == 0:
        console.print(f"[bold red]Error:[/bold red] No JSON versions found in {slug_dir}")
        raise typer.Exit(code=1)

    source_json = slug_dir / f"v{base_version}.json"
    if not source_json.exists():
        console.print(f"[bold red]Error:[/bold red] Version file not found: {source_json}")
        raise typer.Exit(code=1)

    try:
        data = json.loads(source_json.read_text(encoding="utf-8"))
        current_beat = Beat.model_validate(data)
    except Exception as exc:
        console.print(f"[bold red]Failed to load base beat:[/bold red] {exc}")
        raise typer.Exit(code=1)

    console.print(f"[bold cyan]Tweaking {slug} (v{base_version}):[/bold cyan] [italic]\"{instruction}\"[/italic]")
    try:
        updated_beat = tweak_beat(current_beat, instruction)
    except Exception as exc:
        console.print(f"[bold red]Tweak error:[/bold red] {exc}")
        raise typer.Exit(code=1)

    next_v = get_next_version(slug_dir)
    dest_json = slug_dir / f"v{next_v}.json"
    dest_mid = slug_dir / f"v{next_v}.mid"

    dest_json.write_text(updated_beat.model_dump_json(indent=2), encoding="utf-8")
    export_midi(updated_beat, dest_mid)

    console.print(f"[bold green]✓ Successfully generated v{next_v}![/bold green]")
    console.print(f"  [bold]Saved JSON:[/bold] {dest_json}")
    console.print(f"  [bold]Saved MIDI:[/bold] {dest_mid}")

    if open_fl:
        from beatmaker.fl_launcher import open_in_fl

        open_in_fl(dest_mid)


@app.command()
def serve(
    host: Annotated[str, typer.Option("--host", "-h", help="Host interface")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", "-p", help="Port number")] = 8000,
    reload: Annotated[bool, typer.Option("--reload", help="Enable auto-reload for development")] = False,
) -> None:
    """Launch the Beatmaker Web Studio in your browser."""
    import uvicorn

    console.print(f"[bold green]Starting Beatmaker Web Studio on http://{host}:{port}[/bold green]")
    uvicorn.run("beatmaker.web.server:app", host=host, port=port, reload=reload)


@app.command(name="import-back")
def import_back(
    midi_file: Annotated[pathlib.Path, typer.Argument(help="MIDI file exported from FL Studio")],
    as_slug: Annotated[str, typer.Option("--as", help="Slug name to save as")],
) -> None:
    """Import an edited MIDI file from FL Studio back into Beat JSON (Phase 4)."""
    console.print(f"[cyan]Importing {midi_file} back as {as_slug}... (coming in Phase 4)[/cyan]")


@app.command()
def doctor() -> None:
    """Check environment setup, API keys, and FL Studio installation (Phase 5)."""
    console.print("[bold]Running Beatmaker doctor... (coming in Phase 5)[/bold]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
