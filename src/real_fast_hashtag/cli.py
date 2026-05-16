"""CLI interface for rfhashtag."""

import logging
import sys
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

from real_fast_hashtag import __version__
from real_fast_hashtag.config import Settings
from real_fast_hashtag.core import ImageAnalysisResult, ImageAnalyzer
from real_fast_hashtag.core.web_search import WebSearcher
from real_fast_hashtag.exceptions import AnalysisError, ConfigError, MyHashtagError

app = typer.Typer(
    name="rfhashtag",
    help=f"AI-powered hashtag generator for photographers (v{__version__}).",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()
logger = logging.getLogger(__name__)

# Verbosity level that triggers DEBUG logging (--debug / -vv).
DEBUG_VERBOSITY = 3


def _load_dotenv_files() -> None:
    """Load .env from the cwd, ~/.rfhashtag.env, and ~/.env (in that order)."""
    load_dotenv()
    load_dotenv(Path.home() / ".rfhashtag.env")
    load_dotenv(Path.home() / ".env")


def _configure_logging(verbosity: int) -> None:
    """Configure root logging based on verbosity level.

    Level 0 (silent): no console handler.
    Level 1 (default): INFO on console.
    Level 2 (verbose): INFO on console (more output via -v gates in app).
    Level 3 (debug): DEBUG everywhere.
    """
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)

    if verbosity == 0:
        root.addHandler(logging.NullHandler())
        return

    level = logging.DEBUG if verbosity >= DEBUG_VERBOSITY else logging.INFO
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"rfhashtag {__version__}")
        raise typer.Exit()


def _get_location_strings(result: ImageAnalysisResult) -> tuple[str | None, str | None]:
    """Get location strings (DE, EN) from GPS or AI detection."""
    loc_de = None
    loc_en = None

    if result.exif and result.exif.location:
        loc = result.exif.location
        parts_de = []
        parts_en = []
        if loc.city_de:
            parts_de.append(loc.city_de)
        if loc.city_en:
            parts_en.append(loc.city_en)
        if loc.country_de:
            parts_de.append(loc.country_de)
        if loc.country_en:
            parts_en.append(loc.country_en)
        if parts_de:
            loc_de = ", ".join(parts_de)
        if parts_en:
            loc_en = ", ".join(parts_en)
    else:
        loc_de = result.location_de
        loc_en = result.location_en
        if loc_de and not loc_en:
            loc_en = loc_de
        if loc_en and not loc_de:
            loc_de = loc_en

    return loc_de, loc_en


def print_results(result: ImageAnalysisResult) -> None:
    """Print all results in a simple, copyable format."""
    loc_de, loc_en = _get_location_strings(result)

    if result.title_de or result.title_en:
        console.print("[bold cyan]TITEL[/bold cyan]")
        title_de = result.title_de or ""
        title_en = result.title_en or ""

        if loc_de:
            title_de = f"{title_de} ({loc_de})"
        if loc_en:
            title_en = f"{title_en} ({loc_en})"

        console.print(f"{title_de} | {title_en}")
        console.print()

    if result.description_de or result.description_en:
        console.print("[bold cyan]BESCHREIBUNG[/bold cyan]")
        desc_de = result.description_de or ""
        desc_en = result.description_en or ""
        console.print(f"{desc_de} | {desc_en}")
        console.print()

    console.print("[bold cyan]TAGS[/bold cyan]")
    all_tags: list[str] = []

    all_tags.extend(result.caption_en)
    all_tags.extend(result.caption_de)
    all_tags.extend(result.comment_en)
    all_tags.extend(result.comment_de)

    if result.exif and result.exif.location:
        loc = result.exif.location
        if loc.location_tag:
            all_tags.append(loc.location_tag)
        if loc.district_tag and loc.district_tag not in all_tags:
            all_tags.append(loc.district_tag)
        if loc.region_tag:
            all_tags.append(loc.region_tag)
        if loc.region_de:
            region_tag_de = f"#{loc.region_de.lower().replace(' ', '').replace('-', '')}"
            if region_tag_de not in all_tags:
                all_tags.append(region_tag_de)
        if loc.country_tag_en and loc.country_tag_en not in all_tags:
            all_tags.append(loc.country_tag_en)
        if loc.country_tag_de and loc.country_tag_de not in all_tags:
            all_tags.append(loc.country_tag_de)
    elif result.location_tag:
        if result.location_tag not in all_tags:
            all_tags.append(result.location_tag)
        if result.country_tag_en and result.country_tag_en not in all_tags:
            all_tags.append(result.country_tag_en)
        if result.country_tag_de and result.country_tag_de not in all_tags:
            all_tags.append(result.country_tag_de)

    seen: set[str] = set()
    unique_tags: list[str] = []
    for tag in all_tags:
        if tag.lower() not in seen:
            seen.add(tag.lower())
            unique_tags.append(tag)

    console.print(" ".join(unique_tags) if unique_tags else "[dim]Keine Tags[/dim]")
    console.print()


@app.command()
def main(
    image: Annotated[Path, typer.Argument(help="Path to image file.")],
    noprompt: Annotated[
        bool, typer.Option("--noprompt", help="Skip interactive context prompt.")
    ] = False,
    silent: Annotated[
        bool, typer.Option("--silent", "-Q", help="Suppress all console output.")
    ] = False,
    verbose: Annotated[
        bool, typer.Option("--verbose", "-v", help="Print decisions and progress.")
    ] = False,
    debug: Annotated[
        bool, typer.Option("--debug", "-vv", help="Print debug-level details.")
    ] = False,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show version and exit.",
        ),
    ] = False,
) -> None:
    """Generate hashtags for your photo.

    Analyzes the image using AI to generate:
    - Title suggestions (English/German)
    - Description (English/German)
    - Caption hashtags (subtle, artistic)
    - First comment hashtags (reach-focused)
    - Location detection from image content

    By default, you'll be prompted to enter additional context (like
    location or subject). Use --noprompt to skip this, or pipe stdin to
    silence the prompt automatically.
    """
    verbosity = 0 if silent else (3 if debug else (2 if verbose else 1))
    _configure_logging(verbosity)
    _load_dotenv_files()

    if not image.exists():
        console.print(f"[red]Error:[/red] Image not found: {image}")
        raise typer.Exit(1)

    try:
        settings = Settings(verbosity=verbosity)
        settings.require_api_key()
    except ConfigError as e:
        console.print(f"[red]Error:[/red] {e}")
        console.print("[dim]Set ANTHROPIC_API_KEY in .env or via export.[/dim]")
        raise typer.Exit(ConfigError.exit_code) from None

    # Interactive context prompt only when we have a TTY and the user
    # did not opt out via --noprompt.
    user_context: str | None = None
    if not noprompt and sys.stdin.isatty() and verbosity > 0:
        console.print()
        user_input = Prompt.ask(
            "[cyan]Additional context[/cyan] (e.g., location, subject)",
            default="",
        )
        if user_input.strip():
            if verbosity > 0:
                console.print("[dim]Searching for additional information...[/dim]")
            searcher = WebSearcher()
            user_context = searcher.get_context_summary(user_input)

    try:
        if verbosity > 0:
            console.print(f"[dim]Analyzing image: {image}...[/dim]")
        analyzer = ImageAnalyzer(settings=settings)
        result = analyzer.analyze(image, user_context=user_context)
        if verbosity > 0:
            console.print("[green]Analysis complete.[/green]")
            console.print()
    except (AnalysisError, FileNotFoundError, ValueError) as e:
        console.print(f"[red]Error:[/red] Image analysis failed: {e}")
        code = e.exit_code if isinstance(e, MyHashtagError) else 1
        raise typer.Exit(code) from None

    if verbosity == 0:
        return

    console.print()
    console.print(
        Panel(
            "[bold white on blue] MYHASHTAG [/bold white on blue]",
            border_style="blue",
            padding=(0, 2),
        )
    )
    console.print()

    print_results(result)


if __name__ == "__main__":
    app()
