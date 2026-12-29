"""Unit tests for AnySearchScraper."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError
from unittest.mock import MagicMock, patch

import pytest
import requests

from gpt_researcher_anysearch import AnySearchScraper, __version__
from gpt_researcher_anysearch._client import DEFAULT_API_BASE_URL, resolve_agent_header


def _make_response(
    status_code: int = 200,
    payload: object | None = None,
    *,
    json_error: Exception | None = None,
    headers: dict[str, str] | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 400
    if headers is not None:
        resp.headers = headers
    if json_error is not None:
        resp.json.side_effect = json_error
    else:
        resp.json.return_value = payload
    return resp


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "ANYSEARCH_API_KEY",
        "ANYSEARCH_TIMEOUT",
        "ANYSEARCH_MAX_RETRIES",
        "ANYSEARCH_API_BASE_URL",
        "ANYSEARCH_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)


def test_scrape_success_posts_single_url_key_and_headers() -> None:
    mock_resp = _make_response(
        payload={
            "code": 0,
            "message": "success",
            "request_id": "req-ext-1",
            "data": {
                "url": "https://example.com/page",
                "title": "  Example Page  ",
                "content": "# Example\n\nBody text.",
            },
        }
    )
    resolve_agent_header.cache_clear()
    try:
        with (
            patch(
                "gpt_researcher_anysearch._client.package_version",
                side_effect=PackageNotFoundError("gpt-researcher"),
            ),
            patch("requests.Session.post", return_value=mock_resp) as post,
        ):
            scraper = AnySearchScraper("https://example.com/page", session=object())
            content, images, title = scraper.scrape()
    finally:
        resolve_agent_header.cache_clear()

    assert content == "# Example\n\nBody text."
    assert images == []
    assert title == "Example Page"
    assert scraper.failure_reason is None
    assert scraper.last_request_id == "req-ext-1"

    args, kwargs = post.call_args
    assert args[0] == f"{DEFAULT_API_BASE_URL}/v1/extract"
    assert kwargs["json"] == {"url": "https://example.com/page"}
    assert "Authorization" not in kwargs["headers"]
    assert kwargs["headers"]["X-Anysearch-Client"] == f"sdk/{__version__}"
    assert kwargs["headers"]["X-Anysearch-Agent"] == "gpt-researcher"
    assert "X-Anysearch-Host" not in kwargs["headers"]
    assert kwargs["allow_redirects"] is False


def test_scrape_explicit_api_key_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANYSEARCH_API_KEY", "env-key-123")
    mock_resp = _make_response(
        payload={
            "code": 0,
            "message": "success",
            "data": {"title": "OK", "content": "Hello"},
        }
    )
    with patch("requests.Session.post", return_value=mock_resp) as post:
        scraper = AnySearchScraper("https://example.com/page", api_key="explicit-key-456")
        scraper.scrape()

    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer explicit-key-456"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "file:///etc/passwd",
        "ftp://example.com/a",
        "http://:80/foo",
        "http://[invalid",
        "https://example.com:99999/a",
        "https://example.com/has space",
    ],
)
def test_scrape_rejects_invalid_http_url_without_network(bad_url: str) -> None:
    with patch("requests.Session.post") as post:
        scraper = AnySearchScraper(bad_url)
        result = scraper.scrape()

    assert result == ("", [], "")
    assert scraper.failure_reason == "INVALID_URL"
    assert post.call_count == 0


@pytest.mark.parametrize(
    ("status_code", "error_code", "expected_reason"),
    [
        (302, "", "HTTP_ERROR"),
        (422, "extract_failed", "EXTRACT_FAILED"),
        (400, "invalid_extract_url", "INVALID_EXTRACT_URL"),
        (402, "", "QUOTA_EXCEEDED"),
        (402, "daily_free_quota_exhausted", "DAILY_FREE_QUOTA_EXHAUSTED"),
        (429, "", "RATE_LIMITED"),
        (429, "rate_limit_exceeded_user", "RATE_LIMIT_EXCEEDED_USER"),
        (401, "", "AUTH_ERROR"),
        (502, "", "HTTP_ERROR"),
    ],
)
def test_scrape_http_errors(
    status_code: int,
    error_code: str,
    expected_reason: str,
) -> None:
    payload = {
        "code": -1,
        "message": "Failed.",
        "error_code": error_code,
        "request_id": f"req-{status_code}",
    }
    mock_resp = _make_response(status_code=status_code, payload=payload)
    with (
        patch("requests.Session.post", return_value=mock_resp) as post,
        patch("gpt_researcher_anysearch._client.time.sleep"),
    ):
        scraper = AnySearchScraper("https://example.com/page")
        result = scraper.scrape()

    assert post.call_count == (4 if status_code == 429 else 1)
    assert result == ("", [], "")
    assert scraper.failure_reason == expected_reason
    assert scraper.last_request_id == f"req-{status_code}"


@pytest.mark.parametrize("bad_code", [False, True])
def test_scrape_rejects_boolean_code(bad_code: bool) -> None:
    resp = _make_response(
        status_code=200,
        payload={
            "code": bad_code,
            "message": "error",
            "data": {"title": "Bad", "content": "Should not pass"},
        },
    )
    with patch("requests.Session.post", return_value=resp):
        scraper = AnySearchScraper("https://example.com/page")
        assert scraper.scrape() == ("", [], "")
        assert scraper.failure_reason == "EXTRACT_FAILED"


def test_scrape_business_error_empty_content_and_secret_redaction(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "as_sk_extract_secret"
    monkeypatch.setenv("ANYSEARCH_API_KEY", secret)
    biz_err = _make_response(
        status_code=200,
        payload={
            "code": -1,
            "message": f"Denied for {secret}",
            "error_code": "invalid_api_key",
            "request_id": "req-biz-ext",
        },
    )
    with (
        patch("requests.Session.post", return_value=biz_err),
        caplog.at_level(logging.WARNING),
    ):
        scraper = AnySearchScraper("https://example.com/page")
        assert scraper.scrape() == ("", [], "")

    assert scraper.failure_reason == "INVALID_API_KEY"
    assert secret not in caplog.text
    assert "[REDACTED]" in caplog.text

    empty_resp = _make_response(
        status_code=200,
        payload={
            "code": 0,
            "message": "success",
            "data": {"url": "https://example.com/empty", "title": "Empty", "content": "   "},
        },
    )
    with patch("requests.Session.post", return_value=empty_resp):
        scraper_empty = AnySearchScraper("https://example.com/empty")
        assert scraper_empty.scrape() == ("", [], "Empty")
        assert scraper_empty.failure_reason == "EMPTY_CONTENT"


def test_scrape_timeout_connection_error_and_non_json() -> None:
    with patch("requests.Session.post", side_effect=requests.Timeout("slow")):
        s1 = AnySearchScraper("https://example.com/slow")
        assert s1.scrape() == ("", [], "")
        assert s1.failure_reason == "TIMEOUT"

    with patch("requests.Session.post", side_effect=requests.ConnectionError("down")):
        s2 = AnySearchScraper("https://example.com/down")
        assert s2.scrape() == ("", [], "")
        assert s2.failure_reason == "REQUEST_ERROR"

    non_json = _make_response(status_code=200, json_error=ValueError("invalid"))
    with patch("requests.Session.post", return_value=non_json):
        s3 = AnySearchScraper("https://example.com/bad")
        assert s3.scrape() == ("", [], "")
        assert s3.failure_reason == "INVALID_RESPONSE"

    redirect_non_json = _make_response(status_code=302, json_error=ValueError("html"))
    with patch("requests.Session.post", return_value=redirect_non_json):
        s4 = AnySearchScraper("https://example.com/redir")
        assert s4.scrape() == ("", [], "")
        assert s4.failure_reason == "HTTP_ERROR"


def test_scraper_rejects_invalid_key_and_disables_redirects_and_cookies(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for bad_key in ("as_sk_bad\u200b", "as_sk_line1\nas_sk_line2"):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            scraper = AnySearchScraper("https://example.com/page", api_key=bad_key)
        assert scraper.api_key is None
        assert "as_sk" not in caplog.text

    redirect_hits = 0

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            nonlocal redirect_hits
            redirect_hits += 1
            self.send_response(200)
            self.end_headers()

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = json.dumps({"code": -1, "message": "moved"}).encode()
            self.send_response(302)
            self.send_header("Location", "/redirect-target")
            self.send_header("Set-Cookie", "sid=leaked; Path=/")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        scraper = AnySearchScraper("https://example.com/page", base_url=base_url)
        assert scraper.scrape() == ("", [], "")
        assert redirect_hits == 0
        assert scraper.failure_reason == "HTTP_ERROR"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_scraper_retries_429_with_retry_after_and_recovers() -> None:
    r429_a = _make_response(
        status_code=429,
        payload={
            "code": -1,
            "error_code": "rate_limit_exceeded_user",
            "message": "User rate limit exceeded.",
            "request_id": "req-ext-429-1",
        },
        headers={"Retry-After": "1.0"},
    )
    r429_b = _make_response(
        status_code=429,
        payload={
            "code": -1,
            "error_code": "rate_limit_exceeded_user",
            "message": "User rate limit exceeded.",
            "request_id": "req-ext-429-2",
        },
        headers={"Retry-After": "1.4"},
    )
    r_ok = _make_response(
        status_code=200,
        payload={
            "code": 0,
            "message": "success",
            "request_id": "req-ext-ok",
            "data": {"title": "OK", "content": "Body"},
        },
    )
    sleeps: list[float] = []
    with (
        patch("requests.Session.post", side_effect=[r429_a, r429_b, r_ok]) as post,
        patch("gpt_researcher_anysearch._client.time.sleep", side_effect=sleeps.append),
    ):
        scraper = AnySearchScraper("https://example.com/page")
        content, images, title = scraper.scrape()

    assert post.call_count == 3
    assert len(sleeps) == 2
    assert sleeps[0] >= 1.0
    assert sleeps[1] >= 1.4
    assert (content, images, title) == ("Body", [], "OK")
    assert scraper.failure_reason is None
    assert scraper.last_request_id == "req-ext-ok"


def test_scraper_15_workers_30_urls_recover_under_10qps_limit() -> None:
    lock = threading.Lock()
    state: dict[str, object] = {"window_start": 0.0, "count": 0}

    class _RateLimitedHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            now = time.monotonic()
            with lock:
                ws = float(state["window_start"])  # type: ignore[arg-type]
                if now - ws >= 1.0:
                    state["window_start"] = now
                    state["count"] = 0
                cnt = int(state["count"])  # type: ignore[arg-type]
                if cnt >= 10:
                    allowed = False
                else:
                    state["count"] = cnt + 1
                    allowed = True
            if not allowed:
                body = json.dumps(
                    {
                        "code": -1,
                        "error_code": "rate_limit_exceeded_user",
                        "message": "User rate limit exceeded.",
                        "request_id": "req-429",
                    }
                ).encode()
                self.send_response(429)
                self.send_header("Retry-After", "1")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            body = json.dumps(
                {
                    "code": 0,
                    "message": "success",
                    "request_id": "req-ok",
                    "data": {"title": "Page", "content": "Extracted text."},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

    class _QueuedServer(ThreadingHTTPServer):
        request_queue_size = 128
        daemon_threads = True

    server = _QueuedServer(("127.0.0.1", 0), _RateLimitedHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"

        def _run_burst(max_retries: int) -> list[str | None]:
            barrier = threading.Barrier(15)

            def _worker(idx: int) -> str | None:
                scraper = AnySearchScraper(
                    f"https://example.com/{idx}",
                    base_url=base_url,
                    max_retries=max_retries,
                )
                if idx < 15:
                    barrier.wait(timeout=5)
                content, _, _ = scraper.scrape()
                return None if content else scraper.failure_reason

            with ThreadPoolExecutor(max_workers=15) as pool:
                return list(pool.map(_worker, range(30)))

        baseline = _run_burst(0)
        assert baseline.count("RATE_LIMIT_EXCEEDED_USER") >= 5

        with lock:
            state["window_start"] = 0.0
            state["count"] = 0

        recovered = _run_burst(3)
        assert recovered.count(None) == 30
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
