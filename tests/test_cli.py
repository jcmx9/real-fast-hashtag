"""Tests for the CLI interface."""

from typer.testing import CliRunner

from myhashtag.cli import app

runner = CliRunner()


class TestCLI:
    """Tests for CLI commands."""

    def test_help(self) -> None:
        """Test that help command works."""
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "hashtag" in result.stdout.lower()
        assert "image" in result.stdout.lower()

    def test_nonexistent_image(self) -> None:
        """Test with nonexistent image path."""
        result = runner.invoke(app, ["/nonexistent/path.jpg"])
        assert result.exit_code == 1
        assert "not found" in result.stdout.lower()

    def test_no_args_shows_error(self) -> None:
        """Test that no arguments shows error."""
        result = runner.invoke(app, [])
        # Typer exits with code 2 when required arg missing
        assert result.exit_code == 2

    def test_noprompt_option_in_help(self) -> None:
        """Test that --noprompt option appears in help."""
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "--noprompt" in result.stdout
