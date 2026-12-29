"""Entry-point registration and opt-in live API smoke tests."""

from __future__ import annotations

import os
from importlib.metadata import entry_points

import pytest

from gpt_researcher_anysearch import AnySearchScraper, AnySearchSearch


def test_retriever_entry_point_registered() -> None:
    eps = list(entry_points(group="gpt_researcher.retrievers", name="anysearch"))
    assert len(eps) == 1
    loaded = eps[0].load()
    assert isinstance(loaded, type)
    assert loaded is AnySearchSearch
    assert loaded.requires_scraping is True
    assert loaded.cacheable is True


def test_scraper_entry_point_registered() -> None:
    eps = list(entry_points(group="gpt_researcher.scrapers", name="anysearch"))
    assert len(eps) == 1
    loaded = eps[0].load()
    assert isinstance(loaded, type)
    assert loaded is AnySearchScraper


@pytest.mark.skipif(
    os.environ.get("ANYSEARCH_LIVE_TESTS") != "1",
    reason="Set ANYSEARCH_LIVE_TESTS=1 to run live API smoke tests.",
)
def test_live_search_smoke() -> None:
    retriever = AnySearchSearch("Python 3.13 release notes")
    results = retriever.search(max_results=3)
    assert retriever.last_error is None, f"search error: {retriever.last_error}"
    assert len(results) >= 1
    first = results[0]
    assert first["href"].startswith(("http://", "https://"))
    assert isinstance(first["title"], str)
    assert isinstance(first["body"], str)


@pytest.mark.skipif(
    os.environ.get("ANYSEARCH_LIVE_TESTS") != "1",
    reason="Set ANYSEARCH_LIVE_TESTS=1 to run live API smoke tests.",
)
def test_live_extract_smoke() -> None:
    scraper = AnySearchScraper("https://example.com")
    content, image_urls, title = scraper.scrape()
    assert scraper.failure_reason is None, (
        f"extract failed: {scraper.failure_reason} (request_id={scraper.last_request_id})"
    )
    assert image_urls == []
    assert isinstance(title, str)
    assert len(content.strip()) > 0
