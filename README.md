# real-fast-hashtag

> AI-powered Instagram hashtag generator for photographers.

Analyzes a photograph with Claude Vision and returns bilingual titles,
descriptions, caption hashtags, comment hashtags, and a location guess
based on EXIF GPS or on-image landmarks.

## Prerequisites

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/)
- An `ANTHROPIC_API_KEY`

## Installation

```bash
uv tool install git+https://github.com/jcmx9/real-fast-hashtag.git
```

## Configuration

Copy `.env.example` to `.env` and add your key:

```bash
cp .env.example .env
$EDITOR .env
```

`rfhashtag` also reads `~/.env` and `~/.rfhashtag.env` as fallbacks.
Environment variables use the `RFHASHTAG_` prefix (e.g.
`RFHASHTAG_MAX_TOKENS`, `RFHASHTAG_VERBOSITY`).

## Usage

```bash
rfhashtag path/to/photo.jpg
rfhashtag path/to/photo.jpg --noprompt
```

The CLI prints titles, descriptions, and hashtags in a copy-friendly
format. Location is taken from EXIF GPS when present, otherwise inferred
from the image content.

## Development

```bash
git clone git@github.com:jcmx9/real-fast-hashtag.git
cd real-fast-hashtag
uv sync --all-extras
uv run pytest
uv run ruff check --fix . && uv run ruff format .
uv run mypy src/
```

## License

MIT - see [LICENSE](LICENSE).
