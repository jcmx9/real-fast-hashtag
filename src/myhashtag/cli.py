"""CLI interface for myhashtag."""

from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

from myhashtag.core import ImageAnalysisResult, ImageAnalyzer
from myhashtag.core.web_search import WebSearcher

# Load .env file from multiple locations (in order of priority)
# 1. Current directory
# 2. User's home directory (~/.env or ~/.myhashtag.env)
# 3. Package directory
load_dotenv()  # Current directory
load_dotenv(Path.home() / ".myhashtag.env")  # ~/.myhashtag.env
load_dotenv(Path.home() / ".env")  # ~/.env

app = typer.Typer(
    name="myhashtag",
    help="AI-powered hashtag generator for photographers.",
    add_completion=False,
)
console = Console()


def _get_location_strings(result: ImageAnalysisResult) -> tuple[str | None, str | None]:
    """Get location strings (DE, EN) from GPS or AI detection."""
    loc_de = None
    loc_en = None

    # Prefer GPS location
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
    # Fallback to AI detection
    else:
        loc_de = result.location_de
        loc_en = result.location_en
        # If only one language available, use for both
        if loc_de and not loc_en:
            loc_en = loc_de
        if loc_en and not loc_de:
            loc_de = loc_en

    return loc_de, loc_en


def print_results(result: ImageAnalysisResult) -> None:
    """Print all results in a simple, copyable format."""
    loc_de, loc_en = _get_location_strings(result)

    # Title: deutscher Titel (Stadt, Land) | english title (town, country)
    if result.title_de or result.title_en:
        console.print("[bold cyan]TITEL[/bold cyan]")
        title_de = result.title_de or ""
        title_en = result.title_en or ""

        # Add location to titles
        if loc_de:
            title_de = f"{title_de} ({loc_de})"
        if loc_en:
            title_en = f"{title_en} ({loc_en})"

        console.print(f"{title_de} | {title_en}")
        console.print()

    # Description: deutsch | englisch
    if result.description_de or result.description_en:
        console.print("[bold cyan]BESCHREIBUNG[/bold cyan]")
        desc_de = result.description_de or ""
        desc_en = result.description_en or ""
        console.print(f"{desc_de} | {desc_en}")
        console.print()

    # All tags combined
    console.print("[bold cyan]TAGS[/bold cyan]")
    all_tags: list[str] = []

    # Add all hashtags from AI
    all_tags.extend(result.caption_en)
    all_tags.extend(result.caption_de)
    all_tags.extend(result.comment_en)
    all_tags.extend(result.comment_de)

    # Add location tags (bilingual: EN + DE)
    if result.exif and result.exif.location:
        loc = result.exif.location
        # City tags (EN + DE)
        if loc.location_tag:
            all_tags.append(loc.location_tag)
        # District
        if loc.district_tag and loc.district_tag not in all_tags:
            all_tags.append(loc.district_tag)
        # Region (EN + DE)
        if loc.region_tag:
            all_tags.append(loc.region_tag)
        if loc.region_de:
            region_tag_de = f"#{loc.region_de.lower().replace(' ', '').replace('-', '')}"
            if region_tag_de not in all_tags:
                all_tags.append(region_tag_de)
        # Country (EN + DE)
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

    # Remove duplicates while preserving order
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
    image: Annotated[
        Path,
        typer.Argument(help="Path to image file"),
    ],
    noprompt: Annotated[
        bool,
        typer.Option("--noprompt", help="Skip interactive context prompt"),
    ] = False,
) -> None:
    """Generate hashtags for your photo.

    Analyzes the image using AI to generate:
    - Title suggestions (English/German)
    - Description (English/German)
    - Caption hashtags (subtle, artistic)
    - First comment hashtags (reach-focused)
    - Location detection from image content

    By default, you'll be prompted to enter additional context (like location
    or subject). Use --noprompt to skip this.
    """
    if not image.exists():
        console.print(f"[red]Error:[/red] Image not found: {image}")
        raise typer.Exit(1)

    if not ImageAnalyzer.is_available():
        console.print("[red]Error:[/red] ANTHROPIC_API_KEY not set.")
        console.print("[dim]Set it in .env file or via: export ANTHROPIC_API_KEY=...[/dim]")
        raise typer.Exit(1)

    # Interactive prompt for additional context (unless --noprompt)
    user_context: str | None = None
    if not noprompt:
        console.print()
        user_input = Prompt.ask(
            "[cyan]Additional context[/cyan] (e.g., location, subject)",
            default="",
        )
        if user_input.strip():
            console.print("[dim]Searching for additional information...[/dim]")
            searcher = WebSearcher()
            user_context = searcher.get_context_summary(user_input)

    try:
        console.print(f"[dim]Analyzing image: {image}...[/dim]")
        analyzer = ImageAnalyzer()
        result = analyzer.analyze(image, user_context=user_context)
        console.print("[green]Analysis complete.[/green]")
        console.print()
    except (RuntimeError, FileNotFoundError, ValueError) as e:
        console.print(f"[red]Error:[/red] Image analysis failed: {e}")
        raise typer.Exit(1) from None

    # Print header
    console.print()
    console.print(
        Panel(
            "[bold white on blue] MYHASHTAG [/bold white on blue]",
            border_style="blue",
            padding=(0, 2),
        )
    )
    console.print()

    # Print results
    print_results(result)


if __name__ == "__main__":
    app()
