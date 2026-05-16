"""Tests for the CLI interface."""

import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from real_fast_hashtag import __version__
from real_fast_hashtag.cli import _get_location_strings, app
from real_fast_hashtag.core.exif_reader import ExifData, LocationInfo
from real_fast_hashtag.core.image_analyzer import ImageAnalysisResult

runner = CliRunner()
FIXTURE = Path(__file__).parent / "fixtures" / "sample.jpg"


class TestCLI:
    """Tests for CLI commands."""

    def test_help_exits_clean(self) -> None:
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "Usage" in result.stdout

    def test_version_flag(self) -> None:
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert __version__ in result.stdout

    def test_version_short_flag(self) -> None:
        result = runner.invoke(app, ["-V"])
        assert result.exit_code == 0
        assert __version__ in result.stdout

    def test_nonexistent_image(self) -> None:
        result = runner.invoke(app, ["/nonexistent/path.jpg"])
        assert result.exit_code == 1
        assert "not found" in result.stdout.lower()

    def test_no_args_exits_nonzero(self) -> None:
        result = runner.invoke(app, [])
        # Typer's no_args_is_help routes to help text and exits 2.
        assert result.exit_code != 0


class TestGetLocationStrings:
    """_get_location_strings covers both EXIF and AI fallback branches."""

    def test_prefers_exif_gps(self) -> None:
        loc = LocationInfo(
            latitude=50.94,
            longitude=6.96,
            city_en="Cologne",
            city_de="Köln",
            country_en="Germany",
            country_de="Deutschland",
        )
        exif = ExifData(location=loc)
        result = ImageAnalysisResult(
            exif=exif,
            location_en="Berlin, Germany",  # AI guess, should be ignored
            location_de="Berlin, Deutschland",
        )
        de, en = _get_location_strings(result)
        assert "Köln" in de
        assert "Cologne" in en
        # AI guess ignored.
        assert "Berlin" not in en

    def test_falls_back_to_ai(self) -> None:
        result = ImageAnalysisResult(
            location_en="Berlin, Germany",
            location_de="Berlin, Deutschland",
        )
        de, en = _get_location_strings(result)
        assert "Berlin" in de
        assert "Berlin" in en

    def test_mirrors_single_language(self) -> None:
        result = ImageAnalysisResult(location_en="Tokyo, Japan")
        de, en = _get_location_strings(result)
        assert de == "Tokyo, Japan"
        assert en == "Tokyo, Japan"

    def test_help_lists_verbosity_flags(self) -> None:
        # Force a wide terminal so rich does not wrap "--silent" etc. across
        # lines, and strip ANSI so the assertion sees plain text on every
        # platform.
        result = runner.invoke(app, ["--help"], env={"COLUMNS": "200"})
        plain = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout)
        assert "--silent" in plain
        assert "--verbose" in plain
        assert "--debug" in plain
        assert "--noprompt" in plain


class TestCLIIntegration:
    """End-to-end CLI runs with a mocked analyzer."""

    def test_missing_api_key_exits(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        # Isolate from the developer's real .env / ~/.env files.
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        # Patch the analyzer so even if the key somehow leaks in, we don't
        # call the real API.
        with patch("real_fast_hashtag.cli.Settings.require_api_key") as mock_req:
            from real_fast_hashtag.exceptions import ConfigError

            mock_req.side_effect = ConfigError("ANTHROPIC_API_KEY is not set.")
            result = runner.invoke(app, [str(FIXTURE), "--noprompt"])
        assert result.exit_code == 2  # ConfigError.exit_code
        assert "ANTHROPIC_API_KEY" in result.stdout

    @patch("real_fast_hashtag.cli.ImageAnalyzer")
    def test_full_run_with_noprompt(
        self,
        mock_analyzer_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("HOME", str(tmp_path))
        result_obj = ImageAnalysisResult(
            title_en="Hill",
            title_de="Hügel",
            description_en="A hill.",
            description_de="Ein Hügel.",
            caption_en=["#hill"],
            comment_en=["#nature"],
            location_en="Berlin, Germany",
            location_de="Berlin, Deutschland",
        )
        mock_analyzer_cls.return_value.analyze.return_value = result_obj

        result = runner.invoke(app, [str(FIXTURE), "--noprompt"])
        assert result.exit_code == 0
        assert "MYHASHTAG" in result.stdout
        assert "#hill" in result.stdout
        assert "Hill" in result.stdout

    @patch("real_fast_hashtag.cli.ImageAnalyzer")
    def test_silent_suppresses_output(
        self,
        mock_analyzer_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("HOME", str(tmp_path))
        mock_analyzer_cls.return_value.analyze.return_value = ImageAnalysisResult(
            title_en="X", caption_en=["#x"]
        )
        result = runner.invoke(app, [str(FIXTURE), "--noprompt", "--silent"])
        assert result.exit_code == 0
        assert "MYHASHTAG" not in result.stdout
        assert "#x" not in result.stdout

    @patch("real_fast_hashtag.cli.ImageAnalyzer")
    def test_verbose_flag_runs(
        self,
        mock_analyzer_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("HOME", str(tmp_path))
        mock_analyzer_cls.return_value.analyze.return_value = ImageAnalysisResult(title_en="X")
        result = runner.invoke(app, [str(FIXTURE), "--noprompt", "-v"])
        assert result.exit_code == 0

    @patch("real_fast_hashtag.cli.ImageAnalyzer")
    def test_debug_flag_runs(
        self,
        mock_analyzer_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("HOME", str(tmp_path))
        mock_analyzer_cls.return_value.analyze.return_value = ImageAnalysisResult(title_en="X")
        result = runner.invoke(app, [str(FIXTURE), "--noprompt", "-vv"])
        assert result.exit_code == 0

    @patch("real_fast_hashtag.cli.ImageAnalyzer")
    def test_analysis_error_exit_code(
        self,
        mock_analyzer_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        from real_fast_hashtag.exceptions import AnalysisError

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setenv("HOME", str(tmp_path))
        mock_analyzer_cls.return_value.analyze.side_effect = AnalysisError("boom")

        result = runner.invoke(app, [str(FIXTURE), "--noprompt"])
        assert result.exit_code == AnalysisError.exit_code
        assert "boom" in result.stdout
