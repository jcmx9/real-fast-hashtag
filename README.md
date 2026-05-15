# myhashtag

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
uv tool install git+https://github.com/jcmx9/myhashtag.git
```

## Configuration

Copy `.env.example` to `.env` and add your key:

```bash
cp .env.example .env
$EDITOR .env
```

`myhashtag` also reads `~/.env` and `~/.myhashtag.env` as fallbacks.

## Usage

```bash
myhashtag path/to/photo.jpg
myhashtag path/to/photo.jpg --noprompt
```

The CLI prints titles, descriptions, and hashtags in a copy-friendly
format. Location is taken from EXIF GPS when present, otherwise inferred
from the image content.

## Development

```bash
git clone git@github.com:jcmx9/myhashtag.git
cd myhashtag
uv sync --all-extras
uv run pytest
uv run ruff check --fix . && uv run ruff format .
uv run mypy src/
```

## License

MIT - see [LICENSE](LICENSE).
