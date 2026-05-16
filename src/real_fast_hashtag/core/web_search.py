"""Web search module for enriching user context."""

import logging
from dataclasses import dataclass

from ddgs import DDGS

logger = logging.getLogger(__name__)

# Cap user-supplied queries to prevent prompt-injection payloads or
# accidental abuse via the downstream LLM call.
MAX_QUERY_LEN = 500


@dataclass
class SearchResult:
    """Result from web search."""

    title: str
    snippet: str
    url: str


class WebSearcher:
    """Search the web for additional context."""

    def __init__(self, max_results: int = 3) -> None:
        """Initialize the web searcher.

        Args:
            max_results: Maximum number of search results to return.
        """
        self.max_results = max_results

    def search(self, query: str) -> list[SearchResult]:
        """Search for information about a topic.

        Args:
            query: The search query.

        Returns:
            List of search results. Empty on failure (graceful degradation).
        """
        cleaned = query.strip()[:MAX_QUERY_LEN]
        if not cleaned:
            return []

        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(cleaned, max_results=self.max_results))
        except Exception:
            # ddgs does not expose a stable exception hierarchy; log and degrade.
            logger.debug("DDGS search failed for %r", cleaned, exc_info=True)
            return []

        return [
            SearchResult(
                title=r.get("title", ""),
                snippet=r.get("body", ""),
                url=r.get("href", ""),
            )
            for r in results
        ]

    def get_context_summary(self, query: str) -> str:
        """Get a summarized context string for the AI prompt.

        Args:
            query: The user's input to search for.

        Returns:
            A formatted string with the user input and search results,
            suitable for including in an AI prompt.
        """
        results = self.search(query)

        parts = [f"User provided context: {query}"]

        if results:
            parts.append("\nAdditional information from web search:")
            for i, result in enumerate(results, 1):
                parts.append(f"{i}. {result.title}")
                if result.snippet:
                    parts.append(f"   {result.snippet}")

        return "\n".join(parts)
