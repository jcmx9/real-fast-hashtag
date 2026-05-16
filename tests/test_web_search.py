"""Tests for the web search module."""

from unittest.mock import MagicMock, patch

from real_fast_hashtag.core.web_search import SearchResult, WebSearcher


class TestSearchResult:
    """Tests for SearchResult dataclass."""

    def test_creation(self) -> None:
        """Test SearchResult creation."""
        result = SearchResult(
            title="Test Title",
            snippet="Test snippet",
            url="https://example.com",
        )
        assert result.title == "Test Title"
        assert result.snippet == "Test snippet"
        assert result.url == "https://example.com"


class TestWebSearcher:
    """Tests for WebSearcher class."""

    def test_init_default_max_results(self) -> None:
        """Test default max_results value."""
        searcher = WebSearcher()
        assert searcher.max_results == 3

    def test_init_custom_max_results(self) -> None:
        """Test custom max_results value."""
        searcher = WebSearcher(max_results=5)
        assert searcher.max_results == 5

    def test_search_empty_query(self) -> None:
        """Test search with empty query returns empty list."""
        searcher = WebSearcher()
        assert searcher.search("") == []
        assert searcher.search("   ") == []

    @patch("real_fast_hashtag.core.web_search.DDGS")
    def test_search_returns_results(self, mock_ddgs: MagicMock) -> None:
        """Test search returns formatted results."""
        mock_instance = MagicMock()
        mock_instance.__enter__ = MagicMock(return_value=mock_instance)
        mock_instance.__exit__ = MagicMock(return_value=False)
        mock_instance.text.return_value = [
            {"title": "Result 1", "body": "Body 1", "href": "https://example1.com"},
            {"title": "Result 2", "body": "Body 2", "href": "https://example2.com"},
        ]
        mock_ddgs.return_value = mock_instance

        searcher = WebSearcher(max_results=2)
        results = searcher.search("test query")

        assert len(results) == 2
        assert results[0].title == "Result 1"
        assert results[0].snippet == "Body 1"
        assert results[0].url == "https://example1.com"

    @patch("real_fast_hashtag.core.web_search.DDGS")
    def test_search_handles_exception(self, mock_ddgs: MagicMock) -> None:
        """Test search handles exceptions gracefully."""
        mock_ddgs.side_effect = Exception("Network error")

        searcher = WebSearcher()
        results = searcher.search("test query")

        assert results == []

    @patch("real_fast_hashtag.core.web_search.DDGS")
    def test_get_context_summary_with_results(self, mock_ddgs: MagicMock) -> None:
        """Test context summary includes user input and search results."""
        mock_instance = MagicMock()
        mock_instance.__enter__ = MagicMock(return_value=mock_instance)
        mock_instance.__exit__ = MagicMock(return_value=False)
        mock_instance.text.return_value = [
            {"title": "Petersdom", "body": "St. Peter's Basilica in Vatican City", "href": "url"},
        ]
        mock_ddgs.return_value = mock_instance

        searcher = WebSearcher()
        summary = searcher.get_context_summary("Petersdom")

        assert "User provided context: Petersdom" in summary
        assert "Additional information from web search:" in summary
        assert "Petersdom" in summary
        assert "St. Peter's Basilica" in summary

    def test_get_context_summary_empty_query(self) -> None:
        """Test context summary with empty query."""
        searcher = WebSearcher()
        summary = searcher.get_context_summary("")

        assert "User provided context:" in summary

    @patch("real_fast_hashtag.core.web_search.DDGS")
    def test_get_context_summary_no_results(self, mock_ddgs: MagicMock) -> None:
        """Test context summary when search returns no results."""
        mock_instance = MagicMock()
        mock_instance.__enter__ = MagicMock(return_value=mock_instance)
        mock_instance.__exit__ = MagicMock(return_value=False)
        mock_instance.text.return_value = []
        mock_ddgs.return_value = mock_instance

        searcher = WebSearcher()
        summary = searcher.get_context_summary("obscure query")

        assert "User provided context: obscure query" in summary
        assert "Additional information" not in summary
