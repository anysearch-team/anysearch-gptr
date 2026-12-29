"""AnySearch web search and content extraction plugin for GPT Researcher (GPTR)."""

from ._client import __version__
from .retriever import AnySearchSearch
from .scraper import AnySearchScraper

AnySearchRetriever = AnySearchSearch

__all__ = ["AnySearchRetriever", "AnySearchScraper", "AnySearchSearch", "__version__"]
