# Contributing

Thanks for your interest. This guide describes the workflow.

## Prerequisites

- Python >= 3.12
- [uv](https://docs.astral.sh/uv/)
- Git, an SSH key registered with GitHub

## Setting up

```bash
git clone git@github.com:jcmx9/real-fast-hashtag.git
cd real-fast-hashtag
uv sync --all-extras
uv run pre-commit install
```

## Workflow

1. Branch from `dev`:
   ```bash
   git checkout dev
   git pull origin dev
   git checkout -b feature/<short-description>
   ```

2. Implement your change.

3. Verify locally:
   ```bash
   uv run ruff check --fix . && uv run ruff format .
   uv run mypy src/
   uv run pytest
   ```

4. Commit with a [Conventional Commits](https://www.conventionalcommits.org/)
   message:
   ```
   feat(cli): add --json flag
   fix(exif): handle missing GPS IFD
   chore(deps): bump anthropic to 0.45
   ```

5. Push and open a PR against `dev`.

## PR checklist

- [ ] Tests pass (`uv run pytest`).
- [ ] Lint clean (`uv run ruff check`, `uv run ruff format --check`).
- [ ] Types pass (`uv run mypy src/`).
- [ ] New functionality has tests.
- [ ] `CHANGELOG.md` updated under `[Unreleased]`.

## Code standards

- Type hints on all public functions.
- Google-style docstrings on public functions and classes.
- Target coverage: 80 % (current floor is enforced via
  `[tool.coverage.report] fail_under`).
- Ruff is the single linter/formatter.

## Branch naming

| Prefix      | Purpose                  |
|-------------|--------------------------|
| `feature/`  | New feature              |
| `bugfix/`   | Bug fix                  |
| `hotfix/`   | Critical fix off `main`  |
| `docs/`     | Documentation            |
| `refactor/` | Refactoring              |
| `chore/`    | Build / CI / deps        |
