"""Unit tests for AnySearchSearch retriever."""

from __future__ import annotations

import json
import logging
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from gpt_researcher_anysearch import AnySearchRetriever, AnySearchSearch, __version__
from gpt_researcher_anysearch._client import (
    DEFAULT_API_BASE_URL,
    get_http_session,
    parse_domain_params,
    parse_retry_after,
    resolve_agent_header,
    resolve_max_retries,
)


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


def _ok_payload(
    results: list[object],
    *,
    request_id: str = "req-search-1",
    code: int | bool = 0,
    error_code: str = "",
    error_message: str = "",
) -> dict[str, object]:
    body: dict[str, object] = {
        "code": code,
        "message": "success" if code == 0 and not isinstance(code, bool) else "error",
        "request_id": request_id,
        "data": {"results": results},
    }
    if error_code:
        body["error_code"] = error_code
    if error_message:
        body["error_message"] = error_message
    return body


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "ANYSEARCH_API_KEY",
        "ANYSEARCH_TAG",
        "ANYSEARCH_PARAMS",
        "ANYSEARCH_ZONE",
        "ANYSEARCH_LANGUAGE",
        "ANYSEARCH_FORMAT",
        "ANYSEARCH_TIMEOUT",
        "ANYSEARCH_MAX_RETRIES",
        "ANYSEARCH_API_BASE_URL",
        "ANYSEARCH_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)


def test_alias_and_class_flags() -> None:
    assert AnySearchRetriever is AnySearchSearch
    assert AnySearchSearch.requires_scraping is True
    assert AnySearchSearch.cacheable is True


def test_keyless_request_sends_attribution_headers_without_auth() -> None:
    mock_resp = _make_response(payload=_ok_payload([]))
    resolve_agent_header.cache_clear()
    try:
        with (
            patch(
                "gpt_researcher_anysearch._client.package_version",
                side_effect=PackageNotFoundError("gpt-researcher"),
            ),
            patch("requests.Session.post", return_value=mock_resp) as post,
        ):
            AnySearchSearch("python 3.13").search(max_results=5)
    finally:
        resolve_agent_header.cache_clear()

    assert post.call_count == 1
    args, kwargs = post.call_args
    assert args[0] == f"{DEFAULT_API_BASE_URL}/v1/search"
    headers = kwargs["headers"]
    assert "Authorization" not in headers
    assert headers["X-Anysearch-Client"] == f"sdk/{__version__}"
    assert headers["X-Anysearch-Agent"] == "gpt-researcher"
    assert "X-Anysearch-Host" not in headers
    assert headers["User-Agent"] == f"gpt-researcher-anysearch/{__version__}"
    assert headers["Content-Type"] == "application/json"
    assert headers["Accept"] == "application/json"
    assert kwargs["allow_redirects"] is False


def test_whitespace_api_key_omits_auth_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANYSEARCH_API_KEY", "   ")
    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch("query").search()

    assert "Authorization" not in post.call_args.kwargs["headers"]


def test_keyed_request_and_header_override_without_leaking_extras(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANYSEARCH_API_KEY", "env-key-123")
    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch(
            "query",
            headers={
                "anysearch_api_key": "header-key-456",
                "anysearch_timeout": 12,
                "anysearch_api_base_url": "https://hdr.example.test/",
                "X-Other": "do-not-forward",
                "Cookie": "session=secret",
            },
        ).search()

    args, kwargs = post.call_args
    assert args[0] == "https://hdr.example.test/v1/search"
    assert kwargs["timeout"] == 12.0
    headers = kwargs["headers"]
    assert headers["Authorization"] == "Bearer header-key-456"
    assert "X-Other" not in headers
    assert "Cookie" not in headers


def test_explicit_api_key_overrides_header_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANYSEARCH_API_KEY", "env-key-123")
    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch(
            "query",
            headers={"anysearch_api_key": "header-key-456"},
            api_key="explicit-key-789",
        ).search()

    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer explicit-key-789"


def test_constructor_parity_with_gptr_call_sites(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        r1 = AnySearchSearch("q1", query_domains=["example.com"])
        r2 = AnySearchSearch(
            query="q2",
            headers={},
            query_domains=None,
            websocket=object(),
            researcher=object(),
        )
    assert r1.query_domains == ["example.com"]
    assert "query_domains" in caplog.text
    assert r2.query == "q2"
    assert not hasattr(r2, "researcher")
    assert not hasattr(r2, "websocket")


def test_default_payload_omits_format_and_clamps_max_results() -> None:
    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch("hello").search(max_results=50)
        assert post.call_args.kwargs["json"] == {"query": "hello", "max_results": 10}

        AnySearchSearch("hello").search(max_results="not-an-int")  # type: ignore[arg-type]
        assert post.call_args.kwargs["json"]["max_results"] == 7

        assert AnySearchSearch("hello").search(max_results=0) == []
        assert AnySearchSearch("hello").search(max_results=-3) == []
        assert AnySearchSearch("   ").search(max_results=5) == []

    assert post.call_count == 2


def test_optional_settings_and_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("ANYSEARCH_TAG", "finance.quote")
    monkeypatch.setenv("ANYSEARCH_PARAMS", "type=stock, market=US, symbol=NVDA")
    monkeypatch.setenv("ANYSEARCH_ZONE", "INTL")
    monkeypatch.setenv("ANYSEARCH_LANGUAGE", "en")
    monkeypatch.setenv("ANYSEARCH_FORMAT", "markdown")
    monkeypatch.setenv("ANYSEARCH_TIMEOUT", "12.5")
    monkeypatch.setenv("ANYSEARCH_API_BASE_URL", "https://api.example.test/")

    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch("NVDA").search(max_results=3)

    args, kwargs = post.call_args
    assert args[0] == "https://api.example.test/v1/search"
    assert kwargs["timeout"] == 12.5
    assert kwargs["json"] == {
        "query": "NVDA",
        "max_results": 3,
        "tag": "finance.quote",
        "params": {"type": "stock", "market": "US", "symbol": "NVDA"},
        "zone": "intl",
        "language": "en",
        "format": "markdown",
    }

    monkeypatch.setenv("ANYSEARCH_PARAMS", "{invalid json")
    monkeypatch.setenv("ANYSEARCH_ZONE", "mars")
    monkeypatch.setenv("ANYSEARCH_FORMAT", "xml")
    monkeypatch.setenv("ANYSEARCH_API_BASE_URL", "ftp://bad-host")
    monkeypatch.setenv("ANYSEARCH_TIMEOUT", "-5")
    with caplog.at_level(logging.WARNING):
        fallback = AnySearchSearch("fallback")

    assert fallback.params is None
    assert fallback.zone is None
    assert fallback.format is None
    assert fallback.base_url == DEFAULT_API_BASE_URL
    assert fallback.timeout == 30.0
    assert "ANYSEARCH_PARAMS" in caplog.text
    assert "ANYSEARCH_ZONE" in caplog.text
    assert "ANYSEARCH_FORMAT" in caplog.text
    assert "ANYSEARCH_API_BASE_URL" in caplog.text
    assert "ANYSEARCH_TIMEOUT" in caplog.text


@pytest.mark.parametrize("bad_timeout", [True, False])
def test_timeout_rejects_booleans(
    bad_timeout: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        r1 = AnySearchSearch("q", timeout=bad_timeout)
        r2 = AnySearchSearch("q", headers={"anysearch_timeout": bad_timeout})

    assert r1.timeout == 30.0
    assert r2.timeout == 30.0
    assert "boolean ANYSEARCH_TIMEOUT" in caplog.text


def test_json_params_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANYSEARCH_PARAMS", '{"type": "stock", "symbol": "AAPL"}')
    r = AnySearchSearch("AAPL")
    assert r.params == {"type": "stock", "symbol": "AAPL"}


def test_kv_params_comma_quoting_escaping_and_rejection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert parse_domain_params('symbols="AAPL,NVDA",market=US') == {
        "symbols": "AAPL,NVDA",
        "market": "US",
    }
    assert parse_domain_params("company=O'Reilly") == {"company": "O'Reilly"}
    assert parse_domain_params("a=Bob's,b=Tom's") == {"a": "Bob's", "b": "Tom's"}
    assert parse_domain_params(r"path=C:\new\test,market=US") == {
        "path": r"C:\new\test",
        "market": "US",
    }
    assert parse_domain_params(r'note="say \"hi\"",path="C:\new\test"') == {
        "note": 'say "hi"',
        "path": r"C:\new\test",
    }
    assert parse_domain_params("""symbols='AAPL, NVDA', filter="a=b,c" """) == {
        "symbols": "AAPL, NVDA",
        "filter": "a=b,c",
    }

    with caplog.at_level(logging.WARNING):
        assert parse_domain_params("symbols=AAPL,NVDA,market=US") is None
    assert "missing '='" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert parse_domain_params('symbols="AAPL,NVDA') is None
    assert "unclosed quote" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert parse_domain_params("company='O'Reilly") is None
    assert "trailing characters" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert parse_domain_params('a="foo"bar') is None
    assert "trailing characters" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert parse_domain_params('"k"extra=1') is None
    assert "trailing characters" in caplog.text

    for bad_params in (
        {"x": {1, 2}},
        {"x": float("nan")},
        '{"x": NaN}',
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert parse_domain_params(bad_params) is None
        assert "non-JSON-serializable" in caplog.text


@pytest.mark.parametrize(
    ("bad_url", "forbidden"),
    [
        ("https://api.example.test?query=1", None),
        ("https://api.example.test#frag", None),
        ("https://user:secret_pw@api.example.test", "secret_pw"),
        ("http://[invalid", None),
        ("https://api.example.test:99999", None),
        ("https://user:secret_pw@api.example.test:99999", "secret_pw"),
        ("https://user:secret_pw@[invalid", "secret_pw"),
    ],
)
def test_base_url_rejects_invalid_and_malformed_urls(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    bad_url: str,
    forbidden: str | None,
) -> None:
    monkeypatch.setenv("ANYSEARCH_API_BASE_URL", bad_url)
    with caplog.at_level(logging.WARNING):
        retriever = AnySearchSearch("q")

    assert retriever.base_url == DEFAULT_API_BASE_URL
    assert "ANYSEARCH_API_BASE_URL" in caplog.text
    if forbidden:
        assert forbidden not in caplog.text


def test_result_normalization_prefers_content_over_snippet() -> None:
    payload = _ok_payload(
        [
            {
                "title": "  One  ",
                "url": "https://example.com/1",
                "content": "  Cleaned body  ",
                "snippet": "Short snippet",
            },
            {
                "title": "Two",
                "url": "https://example.com/2",
                "content": "   ",
                "snippet": "Fallback snippet",
            },
            {"title": "Missing URL", "snippet": "ignored"},
            "not-a-dict",
            {"title": "Three", "url": "https://example.com/3", "snippet": "Third"},
        ]
    )
    mock_resp = _make_response(payload=payload)
    with patch("requests.Session.post", return_value=mock_resp):
        retriever = AnySearchSearch("q")
        results = retriever.search(max_results=2)

    assert results == [
        {"title": "One", "href": "https://example.com/1", "body": "Cleaned body"},
        {"title": "Two", "href": "https://example.com/2", "body": "Fallback snippet"},
    ]
    assert retriever.last_request_id == "req-search-1"
    assert retriever.last_error is None


def test_result_normalization_filters_non_http_and_malformed_urls() -> None:
    payload = _ok_payload(
        [
            {"title": "JS", "url": "javascript:alert(1)", "snippet": "bad"},
            {"title": "FTP", "url": "ftp://example.com/file", "snippet": "bad"},
            {"title": "NoHost", "url": "http://:80/bad", "snippet": "bad"},
            {"title": "BadIPv6", "url": "http://[invalid", "snippet": "bad"},
            {"title": "Spaces", "url": "https://example.com/has space", "snippet": "bad"},
            {"title": "Good1", "url": "https://example.com/ok1", "snippet": "ok1"},
            {"title": "Good2", "url": "http://example.com/ok2", "snippet": "ok2"},
        ]
    )
    mock_resp = _make_response(payload=payload)
    with patch("requests.Session.post", return_value=mock_resp):
        results = AnySearchSearch("q").search(max_results=2)

    assert results == [
        {"title": "Good1", "href": "https://example.com/ok1", "body": "ok1"},
        {"title": "Good2", "href": "http://example.com/ok2", "body": "ok2"},
    ]


@pytest.mark.parametrize(
    ("status_code", "expected_fragment"),
    [
        (301, "http error 301"),
        (302, "http error 302"),
        (401, "authentication failed"),
        (402, "quota exceeded"),
        (403, "authentication failed"),
        (429, "rate limit exceeded"),
        (500, "http error 500"),
    ],
)
def test_http_errors_return_empty_and_record_diagnostic(
    status_code: int,
    expected_fragment: str,
) -> None:
    payload = {
        "code": -1,
        "message": "Request denied",
        "error_code": "ERR_CODE",
        "request_id": f"req-{status_code}",
    }
    mock_resp = _make_response(status_code=status_code, payload=payload)
    with (
        patch("requests.Session.post", return_value=mock_resp) as post,
        patch("gpt_researcher_anysearch._client.time.sleep"),
    ):
        retriever = AnySearchSearch("q")
        results = retriever.search()

    assert post.call_count == (4 if status_code == 429 else 1)
    assert results == []
    assert retriever.last_request_id == f"req-{status_code}"
    assert retriever.last_error is not None
    assert expected_fragment in retriever.last_error.lower()
    assert f"req-{status_code}" in retriever.last_error


@pytest.mark.parametrize("bad_code", [False, True])
def test_business_error_rejects_boolean_code(bad_code: bool) -> None:
    mock_resp = _make_response(status_code=200, payload=_ok_payload([], code=bad_code))
    with patch("requests.Session.post", return_value=mock_resp):
        retriever = AnySearchSearch("q")
        results = retriever.search()

    assert results == []
    assert retriever.last_error is not None
    assert f"code={bad_code}" in retriever.last_error


def test_business_error_non_zero_code_and_secret_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "as_sk_super_secret_token"
    monkeypatch.setenv("ANYSEARCH_API_KEY", secret)
    payload = {
        "code": -1,
        "message": f"Invalid key {secret}",
        "error_code": "INVALID_API_KEY",
        "request_id": "req-biz-1",
    }
    mock_resp = _make_response(status_code=200, payload=payload)
    with patch("requests.Session.post", return_value=mock_resp):
        retriever = AnySearchSearch("q")
        results = retriever.search()

    assert results == []
    assert retriever.last_request_id == "req-biz-1"
    assert retriever.last_error is not None
    assert secret not in retriever.last_error
    assert "[REDACTED]" in retriever.last_error


def test_soft_failure_http_200_code_zero_with_error_code(
    caplog: pytest.LogCaptureFixture,
) -> None:
    empty_payload = _ok_payload(
        [],
        request_id="req-soft-empty",
        error_code="UPSTREAM_TIMEOUT",
        error_message="Upstream search timed out.",
    )
    mock_resp = _make_response(payload=empty_payload)
    with (
        patch("requests.Session.post", return_value=mock_resp),
        caplog.at_level(logging.WARNING),
    ):
        retriever = AnySearchSearch("q")
        results = retriever.search()

    assert results == []
    assert retriever.last_request_id == "req-soft-empty"
    assert retriever.last_error is not None
    assert "UPSTREAM_TIMEOUT" in retriever.last_error
    assert "req-soft-empty" in retriever.last_error

    partial_payload = _ok_payload(
        [{"title": "Partial", "url": "https://example.com/p", "snippet": "ok"}],
        request_id="req-soft-partial",
        error_code="PARTIAL_FAILURE",
        error_message="One upstream route failed.",
    )
    mock_resp_partial = _make_response(payload=partial_payload)
    caplog.clear()
    with (
        patch("requests.Session.post", return_value=mock_resp_partial),
        caplog.at_level(logging.WARNING),
    ):
        retriever_partial = AnySearchSearch("q")
        partial_results = retriever_partial.search()

    assert len(partial_results) == 1
    assert retriever_partial.last_error is None
    assert "PARTIAL_FAILURE" in caplog.text


def test_timeout_request_error_and_non_json() -> None:
    with patch("requests.Session.post", side_effect=requests.Timeout("boom")):
        r1 = AnySearchSearch("q")
        assert r1.search() == []
        assert r1.last_error is not None and "timed out" in r1.last_error.lower()

    with patch("requests.Session.post", side_effect=requests.ConnectionError("offline")):
        r2 = AnySearchSearch("q")
        assert r2.search() == []
        assert r2.last_error is not None and "offline" in r2.last_error.lower()

    non_json = _make_response(status_code=200, json_error=ValueError("bad json"))
    with patch("requests.Session.post", return_value=non_json):
        r3 = AnySearchSearch("q")
        assert r3.search() == []
        assert r3.last_error is not None and "non-json" in r3.last_error.lower()

    redirect_non_json = _make_response(status_code=302, json_error=ValueError("html"))
    with patch("requests.Session.post", return_value=redirect_non_json):
        r4 = AnySearchSearch("q")
        assert r4.search() == []
        assert r4.last_error == "AnySearch HTTP error 302."


def test_thread_local_session_reuse_and_isolation() -> None:
    s1 = get_http_session()
    s2 = get_http_session()
    assert isinstance(s1, requests.Session)
    assert s1 is s2

    other: list[requests.Session] = []

    def worker() -> None:
        other.append(get_http_session())

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=5)

    assert len(other) == 1
    assert isinstance(other[0], requests.Session)
    assert other[0] is not s1


def test_resolve_agent_header_with_and_without_gptr_version() -> None:
    resolve_agent_header.cache_clear()
    try:
        with patch(
            "gpt_researcher_anysearch._client.package_version",
            return_value="0.17.0",
        ):
            assert resolve_agent_header() == "gpt-researcher/0.17.0"
        resolve_agent_header.cache_clear()
        with patch(
            "gpt_researcher_anysearch._client.package_version",
            side_effect=PackageNotFoundError("gpt-researcher"),
        ):
            assert resolve_agent_header() == "gpt-researcher"
        resolve_agent_header.cache_clear()
        with patch(
            "gpt_researcher_anysearch._client.package_version",
            return_value="bad version!",
        ):
            assert resolve_agent_header() == "gpt-researcher"
        resolve_agent_header.cache_clear()
        with patch(
            "gpt_researcher_anysearch._client.package_version",
            return_value=None,
        ):
            assert resolve_agent_header() == "gpt-researcher"
        resolve_agent_header.cache_clear()
        with patch(
            "gpt_researcher_anysearch._client.package_version",
            side_effect=RuntimeError("corrupt metadata"),
        ):
            assert resolve_agent_header() == "gpt-researcher"
    finally:
        resolve_agent_header.cache_clear()


@pytest.mark.parametrize(
    "bad_key",
    [
        "\u200bas_sk_secret",
        "as_sk_secret\u200b",
        "\u200b",
        "\u201cas_sk_secret\u201d",
        "as_sk_line1\nas_sk_line2",
        "as_sk part1",
    ],
)
def test_invalid_api_key_characters_rejected_without_leaking_secret(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    bad_key: str,
) -> None:
    mock_resp = _make_response(payload=_ok_payload([]))
    with (
        caplog.at_level(logging.WARNING),
        patch("requests.Session.post", return_value=mock_resp) as post,
    ):
        r1 = AnySearchSearch("q", api_key=bad_key)
        assert r1.api_key is None
        r1.search()
        assert "Authorization" not in post.call_args.kwargs["headers"]

    assert "as_sk" not in caplog.text
    assert "Ignoring invalid api_key" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        r2 = AnySearchSearch("q", headers={"anysearch_api_key": bad_key})
    assert r2.api_key is None
    assert "as_sk" not in caplog.text
    assert "headers['anysearch_api_key']" in caplog.text

    caplog.clear()
    monkeypatch.setenv("ANYSEARCH_API_KEY", bad_key)
    with caplog.at_level(logging.WARNING):
        r3 = AnySearchSearch("q")
    assert r3.api_key is None
    assert "as_sk" not in caplog.text
    assert "ANYSEARCH_API_KEY" in caplog.text


def test_post_init_mutated_invalid_key_is_caught_and_redacted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = json.dumps(_ok_payload([])).encode()
            self.send_response(200)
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
        for mutated in ("as_sk_mut\u200b", "as_sk_mut\nline2"):
            caplog.clear()
            retriever = AnySearchSearch("q", base_url=base_url)
            retriever.api_key = mutated
            with caplog.at_level(logging.WARNING):
                assert retriever.search() == []
            assert retriever.last_error is not None
            assert "as_sk_mut" not in retriever.last_error
            assert "as_sk_mut" not in caplog.text
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_real_http_session_disables_redirects_and_cookies() -> None:
    state: dict[str, object] = {
        "mode": "redirect",
        "redirect_hits": 0,
        "cookie_headers": [],
    }

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state["redirect_hits"] = int(state["redirect_hits"]) + 1  # type: ignore[arg-type]
            self.send_response(200)
            self.end_headers()

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            cookie_hdr = self.headers.get("Cookie")
            if cookie_hdr:
                state["cookie_headers"].append(cookie_hdr)  # type: ignore[union-attr]
            if state["mode"] == "redirect":
                body = json.dumps({"code": -1, "message": "moved"}).encode()
                self.send_response(302)
                self.send_header("Location", "/redirect-target")
                self.send_header("Set-Cookie", "sid=leaked; Path=/")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = json.dumps(_ok_payload([])).encode()
            self.send_response(200)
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
        session = get_http_session()
        session.cookies.clear()

        r_redir = AnySearchSearch("q", base_url=base_url)
        assert r_redir.search() == []
        assert state["redirect_hits"] == 0
        assert r_redir.last_error is not None and "302" in r_redir.last_error
        assert len(session.cookies) == 0

        state["mode"] = "ok"
        r_ok = AnySearchSearch("q", base_url=base_url)
        assert r_ok.search() == []
        assert r_ok.last_error is None
        assert r_ok.search() == []
        assert state["cookie_headers"] == []
        assert len(session.cookies) == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_resolve_max_retries_precedence_clamping_and_validation(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert resolve_max_retries() == 3

    monkeypatch.setenv("ANYSEARCH_MAX_RETRIES", "2")
    assert resolve_max_retries() == 2
    assert resolve_max_retries(headers={"anysearch_max_retries": "1"}) == 1
    assert resolve_max_retries(override=0, headers={"anysearch_max_retries": 4}) == 0
    assert resolve_max_retries(override="  ", headers={"anysearch_max_retries": "  "}) == 2

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert resolve_max_retries(override=9) == 5
    assert "Clamping ANYSEARCH_MAX_RETRIES=9" in caplog.text

    for bad_value in (True, False, -1, 1.5, "abc"):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert resolve_max_retries(override=bad_value) == 3  # type: ignore[arg-type]
        assert "ANYSEARCH_MAX_RETRIES" in caplog.text


def test_parse_retry_after_numeric_http_date_and_invalid() -> None:
    assert parse_retry_after("1") == 1.0
    assert parse_retry_after(" 0.25 ") == 0.25
    assert parse_retry_after("0") == 0.0
    assert parse_retry_after("-2") is None
    assert parse_retry_after("nan") is None
    assert parse_retry_after("inf") is None
    assert parse_retry_after("") is None
    assert parse_retry_after("not-a-date") is None
    assert parse_retry_after(None) is None
    assert parse_retry_after(MagicMock()) is None

    # RFC 7231 HTTP-date 3 seconds after a fixed reference timestamp.
    fixed_now = 1_700_000_000.0
    assert parse_retry_after("Tue, 14 Nov 2023 22:13:23 GMT", now=fixed_now) == pytest.approx(3.0)
    assert parse_retry_after("Tue, 14 Nov 2023 22:13:10 GMT", now=fixed_now) == 0.0


def test_search_retries_429_with_retry_after_and_recovers() -> None:
    r429_a = _make_response(
        status_code=429,
        payload={
            "code": -1,
            "error_code": "rate_limit_exceeded_user",
            "message": "User rate limit exceeded.",
            "request_id": "req-429-1",
        },
        headers={"Retry-After": "1.2"},
    )
    r429_b = _make_response(
        status_code=429,
        payload={
            "code": -1,
            "error_code": "rate_limit_exceeded_user",
            "message": "User rate limit exceeded.",
            "request_id": "req-429-2",
        },
        headers={"retry-after": "1.5"},
    )
    r_ok = _make_response(
        status_code=200,
        payload=_ok_payload(
            [{"title": "Recovered", "url": "https://example.com/ok", "snippet": "ok"}],
            request_id="req-ok-after-429",
        ),
    )
    sleeps: list[float] = []
    with (
        patch("requests.Session.post", side_effect=[r429_a, r429_b, r_ok]) as post,
        patch("gpt_researcher_anysearch._client.time.sleep", side_effect=sleeps.append),
    ):
        retriever = AnySearchSearch("q")
        results = retriever.search(max_results=1)

    assert post.call_count == 3
    assert len(sleeps) == 2
    assert sleeps[0] >= 1.2
    assert sleeps[1] >= 1.5
    assert r429_a.close.call_count == 1
    assert r429_b.close.call_count == 1
    assert len(results) == 1
    assert retriever.last_error is None
    assert retriever.last_request_id == "req-ok-after-429"


def test_search_429_fails_fast_when_retry_after_exceeds_cap_or_timeout() -> None:
    resp_cap = _make_response(
        status_code=429,
        payload={"code": -1, "error_code": "rate_limit_exceeded_user", "request_id": "req-cap"},
        headers={"Retry-After": "30"},
    )
    with (
        patch("requests.Session.post", return_value=resp_cap) as post,
        patch("gpt_researcher_anysearch._client.time.sleep") as sleep,
    ):
        r1 = AnySearchSearch("q", timeout=10.0)
        assert r1.search() == []
    assert post.call_count == 1
    assert sleep.call_count == 0
    assert r1.last_error is not None and "429" in r1.last_error

    resp_timeout = _make_response(
        status_code=429,
        payload={"code": -1, "error_code": "rate_limit_exceeded_user", "request_id": "req-to"},
        headers={"Retry-After": "2"},
    )
    with (
        patch("requests.Session.post", return_value=resp_timeout) as post,
        patch("gpt_researcher_anysearch._client.time.sleep") as sleep,
    ):
        r2 = AnySearchSearch("q", timeout=0.4)
        assert r2.search() == []
    assert post.call_count == 1
    assert sleep.call_count == 0
    assert r2.last_error is not None and "429" in r2.last_error


def test_urlless_vertical_cards_mixed_batch_and_descriptor() -> None:
    assert AnySearchSearch.requires_scraping is True
    assert AnySearchSearch("plain query").requires_scraping is True
    assert AnySearchSearch("NVDA", tag="finance.quote").requires_scraping is False

    quote_payload = _ok_payload(
        [
            {
                "title": "NVDA US 实时快照",
                "url": "",
                "snippet": "NVDA 140.1100",
                "content": "price: 140.11 currency: USD",
                "published_at": "2026-12-30T00:00:00Z",
                "metadata": '{"price":140.11}',
            },
            {
                "title": "Metadata only card",
                "url": "   ",
                "snippet": "",
                "content": "",
                "metadata": '{"symbol":"NVDA","change":-1.74}',
            },
            {"title": "Empty shell", "url": "", "snippet": "  ", "content": "", "metadata": ""},
            {"title": "Missing url key", "content": "ignored"},
            {"title": "Bad JS", "url": "javascript:alert(1)", "content": "bad"},
            {"title": "Bad FTP", "url": "ftp://example.com/a", "content": "bad"},
            {"title": "NoHost", "url": "http://:80/bad", "content": "bad"},
        ]
    )
    with patch("requests.Session.post", return_value=_make_response(payload=quote_payload)):
        retriever = AnySearchSearch("NVDA", tag="finance.quote")
        results = retriever.search(max_results=10)

    assert len(results) == 2
    first = results[0]
    assert re.match(r"^urn:anysearch:finance\.quote:[0-9a-f]{12}$", first["href"])
    assert first["body"] == "price: 140.11 currency: USD"
    assert "Title: NVDA US 实时快照" in first["raw_content"]
    assert "tag=finance.quote" in first["raw_content"]
    assert "published_at=2026-12-30T00:00:00Z" in first["raw_content"]
    assert "Summary: NVDA 140.1100" in first["raw_content"]
    assert "price: 140.11 currency: USD" in first["raw_content"]

    second = results[1]
    assert re.match(r"^urn:anysearch:finance\.quote:[0-9a-f]{12}$", second["href"])
    assert second["body"] == '{"symbol":"NVDA","change":-1.74}'
    assert "raw_content" in second

    # Mixed batch (ip.patent style) + fresh cached/initial_results instance check.
    mixed_payload = _ok_payload(
        [
            {
                "title": "Patent Card",
                "url": "",
                "snippet": "Assignee: KAIST",
                "content": "Structured patent card text",
            },
            {
                "title": "Google Patent",
                "url": "https://patents.google.com/patent/US12165284B2/en",
                "snippet": "Patent web page",
                "content": "Summary of patent web page",
            },
        ]
    )
    with patch("requests.Session.post", return_value=_make_response(payload=mixed_payload)):
        patent_retriever = AnySearchSearch("transformer", tag="ip.patent")
        mixed = patent_retriever.search(max_results=5)

    assert len(mixed) == 2
    assert mixed[0]["href"].startswith("urn:anysearch:ip.patent:")
    assert "raw_content" in mixed[0]
    assert mixed[1]["href"] == "https://patents.google.com/patent/US12165284B2/en"
    assert "raw_content" not in mixed[1]

    # Simulate GPTR 0.17.0 / 0.18.1 routing on a fresh tagged instance (cache hit).
    fresh = AnySearchSearch("transformer", tag="ip.patent")
    assert fresh.requires_scraping is False
    new_urls: list[str] = []
    prefetched: list[dict[str, str]] = []
    for item in mixed:
        url = item.get("href") or item.get("url")
        raw_content = item.get("raw_content")
        if not url:
            continue
        if (
            fresh.requires_scraping is True
            or not raw_content
            or (fresh.requires_scraping is not False and len(raw_content) <= 100)
        ):
            new_urls.append(url)
        else:
            prefetched.append({"url": url, "raw_content": raw_content})
    assert new_urls == ["https://patents.google.com/patent/US12165284B2/en"]
    assert len(prefetched) == 1
    assert prefetched[0]["url"].startswith("urn:anysearch:ip.patent:")

    # Untagged instance flips requires_scraping only while inline cards are returned.
    untagged = AnySearchSearch("untagged")
    assert untagged.requires_scraping is True
    with patch("requests.Session.post", return_value=_make_response(payload=mixed_payload)):
        untagged.search()
    assert untagged.requires_scraping is False
    web_only = _ok_payload(
        [{"title": "Web", "url": "https://example.com", "snippet": "web body"}]
    )
    with patch("requests.Session.post", return_value=_make_response(payload=web_only)):
        untagged.search()
    assert untagged.requires_scraping is True


def test_format_kwarg_and_clamp_max_results_overflow(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("ANYSEARCH_FORMAT", "json")
    r_ok = AnySearchSearch("q", format="markdown", headers={"anysearch_format": "json"})
    assert r_ok.format == "markdown"

    with caplog.at_level(logging.WARNING):
        r_bad = AnySearchSearch("q", format="xml")
    assert r_bad.format is None
    assert "ANYSEARCH_FORMAT" in caplog.text

    mock_resp = _make_response(payload=_ok_payload([]))
    with patch("requests.Session.post", return_value=mock_resp) as post:
        AnySearchSearch("hello").search(max_results=float("inf"))  # type: ignore[arg-type]
        assert post.call_args.kwargs["json"]["max_results"] == 7
        AnySearchSearch("hello").search(max_results=float("-inf"))  # type: ignore[arg-type]
        assert post.call_args.kwargs["json"]["max_results"] == 7


def test_invalid_explicit_or_header_api_key_falls_back_to_env(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("ANYSEARCH_API_KEY", "as_sk_env_valid")
    with caplog.at_level(logging.WARNING):
        r1 = AnySearchSearch("q", api_key="as_sk_bad\u200b")
        r2 = AnySearchSearch("q", headers={"anysearch_api_key": "as_sk_bad\nline"})
        r3 = AnySearchSearch("q", api_key=12345)  # type: ignore[arg-type]
    assert r1.api_key == "as_sk_env_valid"
    assert r2.api_key == "as_sk_env_valid"
    assert r3.api_key == "as_sk_env_valid"
    assert "as_sk_bad" not in caplog.text
    assert "Ignoring invalid api_key" in caplog.text
    assert "Ignoring invalid headers['anysearch_api_key']" in caplog.text


def test_session_blocks_netrc_auth_in_keyless_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    netrc_file = tmp_path / "netrc"
    netrc_file.write_text(
        "default login leaked_netrc_user password leaked_netrc_secret\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("NETRC", str(netrc_file))

    seen_auth: list[str | None] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            seen_auth.append(self.headers.get("Authorization"))
            body = json.dumps(_ok_payload([])).encode()
            self.send_response(200)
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
        AnySearchSearch("q", base_url=base_url).search()
        AnySearchSearch("q", api_key="as_sk_ok", base_url=base_url).search()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert seen_auth == [None, "Bearer as_sk_ok"]
