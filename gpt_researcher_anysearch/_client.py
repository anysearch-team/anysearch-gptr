"""Shared client helpers for the AnySearch GPT Researcher plugin."""

from __future__ import annotations

import functools
import json
import logging
import math
import os
import random
import re
import threading
import time
from collections.abc import Mapping
from datetime import UTC
from email.utils import parsedate_to_datetime
from http.cookiejar import DefaultCookiePolicy
from importlib.metadata import version as package_version
from typing import Any
from urllib.parse import urlsplit

import requests

__version__ = "0.1.0"

DEFAULT_API_BASE_URL = "https://api.anysearch.com"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 3
MIN_MAX_RETRIES = 0
MAX_MAX_RETRIES = 5
_RETRY_BASE_DELAY = 0.6
_MAX_RETRY_DELAY = 5.0
_RETRY_JITTER_MIN = 0.05
_RETRY_JITTER_MAX = 0.55
MIN_RESULTS = 1
MAX_RESULTS = 10
DEFAULT_MAX_RESULTS = 7

CLIENT_HEADER = f"sdk/{__version__}"
AGENT_NAME = "gpt-researcher"
_AGENT_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$")
_VISIBLE_ASCII_KEY_RE = re.compile(r"^[\x21-\x7e]+$")
USER_AGENT = f"gpt-researcher-anysearch/{__version__}"


@functools.lru_cache(maxsize=1)
def resolve_agent_header() -> str:
    """Build ``X-Anysearch-Agent`` as ``gpt-researcher[/<installed-version>]``."""
    try:
        installed = (package_version("gpt-researcher") or "").strip()
    except Exception:
        return AGENT_NAME
    if installed and _AGENT_VERSION_RE.match(installed):
        return f"{AGENT_NAME}/{installed}"
    return AGENT_NAME

logger = logging.getLogger(__name__)
_thread_local = threading.local()


def _disable_netrc_auth(
    request: requests.PreparedRequest,
) -> requests.PreparedRequest:
    """Prevent ``requests`` from reading host ``~/.netrc`` in keyless mode."""
    return request


def get_http_session() -> requests.Session:
    """Return a per-thread cookie-less, netrc-disabled ``requests.Session``."""
    session = getattr(_thread_local, "session", None)
    if not isinstance(session, requests.Session):
        session = requests.Session()
        session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=()))
        session.auth = _disable_netrc_auth
        _thread_local.session = session
    elif session.auth is None:
        session.auth = _disable_netrc_auth
    return session


def is_valid_http_url(value: Any) -> bool:
    """Return whether ``value`` is a well-formed HTTP(S) URL with a hostname."""
    if not isinstance(value, str):
        return False
    candidate = value.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return False
    try:
        parsed = urlsplit(candidate)
        _ = parsed.port
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname)


def is_success_code(code: Any) -> bool:
    """Return whether an API envelope ``code`` represents success (excluding booleans)."""
    if isinstance(code, bool):
        return False
    return code in (0, "0", None)


def resolve_api_key(
    headers: Mapping[str, Any] | None = None,
    *,
    api_key: str | None = None,
) -> str | None:
    """Resolve optional API key from explicit argument, caller headers, or environment."""
    header_key = headers.get("anysearch_api_key") if isinstance(headers, Mapping) else None
    candidates = (
        ("api_key", api_key),
        ("headers['anysearch_api_key']", header_key),
        ("ANYSEARCH_API_KEY", os.environ.get("ANYSEARCH_API_KEY")),
    )
    for source, raw in candidates:
        if raw is None:
            continue
        if not isinstance(raw, str):
            logger.warning(
                "Ignoring invalid %s: expected a string of visible ASCII characters.",
                source,
            )
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        if not _VISIBLE_ASCII_KEY_RE.match(stripped):
            logger.warning(
                "Ignoring invalid %s: API key must contain only visible ASCII characters "
                "(no whitespace, newlines, or invisible/non-ASCII characters).",
                source,
            )
            continue
        return stripped
    return None


def resolve_base_url(
    override: str | None = None,
    headers: Mapping[str, Any] | None = None,
) -> str:
    """Resolve and validate the AnySearch API base URL."""
    raw: Any = override if isinstance(override, str) and override.strip() else None
    if raw is None and isinstance(headers, Mapping):
        for header_key in ("anysearch_api_base_url", "anysearch_base_url"):
            candidate_header = headers.get(header_key)
            if isinstance(candidate_header, str) and candidate_header.strip():
                raw = candidate_header
                break
    if raw is None:
        raw = (
            os.environ.get("ANYSEARCH_API_BASE_URL")
            or os.environ.get("ANYSEARCH_BASE_URL")
            or DEFAULT_API_BASE_URL
        )
    if not isinstance(raw, str):
        return DEFAULT_API_BASE_URL
    candidate = raw.strip().rstrip("/")
    if not candidate:
        return DEFAULT_API_BASE_URL
    try:
        parsed = urlsplit(candidate)
        _ = parsed.port
        has_userinfo = parsed.username is not None or parsed.password is not None
        invalid = (
            any(ch.isspace() for ch in candidate)
            or parsed.scheme.lower() not in ("http", "https")
            or not parsed.hostname
            or has_userinfo
            or bool(parsed.query)
            or bool(parsed.fragment)
        )
    except ValueError:
        has_userinfo = "@" in candidate
        invalid = True
    if invalid:
        if has_userinfo:
            logger.warning(
                "Ignoring invalid ANYSEARCH_API_BASE_URL containing embedded credentials; "
                "using %s.",
                DEFAULT_API_BASE_URL,
            )
        else:
            logger.warning(
                "Ignoring invalid ANYSEARCH_API_BASE_URL=%r; using %s.",
                raw,
                DEFAULT_API_BASE_URL,
            )
        return DEFAULT_API_BASE_URL
    return candidate


def resolve_timeout(
    override: float | int | str | None = None,
    headers: Mapping[str, Any] | None = None,
) -> float:
    """Resolve a positive finite request timeout in seconds."""
    raw: Any = override
    if raw is None and isinstance(headers, Mapping):
        raw = headers.get("anysearch_timeout")
    if raw is None:
        raw = os.environ.get("ANYSEARCH_TIMEOUT")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return DEFAULT_TIMEOUT
    if isinstance(raw, bool):
        logger.warning(
            "Ignoring invalid boolean ANYSEARCH_TIMEOUT=%r; using %ss.",
            raw,
            DEFAULT_TIMEOUT,
        )
        return DEFAULT_TIMEOUT
    try:
        timeout = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "Ignoring invalid ANYSEARCH_TIMEOUT=%r; using %ss.",
            raw,
            DEFAULT_TIMEOUT,
        )
        return DEFAULT_TIMEOUT
    if not math.isfinite(timeout) or timeout <= 0:
        logger.warning(
            "Ignoring non-positive or non-finite ANYSEARCH_TIMEOUT=%r; using %ss.",
            raw,
            DEFAULT_TIMEOUT,
        )
        return DEFAULT_TIMEOUT
    return timeout


def resolve_max_retries(
    override: int | str | None = None,
    headers: Mapping[str, Any] | None = None,
) -> int:
    """Resolve the bounded HTTP 429 retry count (clamped to ``0..5``)."""
    raw: Any = override
    if isinstance(raw, str) and not raw.strip():
        raw = None
    if raw is None and isinstance(headers, Mapping):
        raw = headers.get("anysearch_max_retries")
        if isinstance(raw, str) and not raw.strip():
            raw = None
    if raw is None:
        raw = os.environ.get("ANYSEARCH_MAX_RETRIES")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return DEFAULT_MAX_RETRIES
    if isinstance(raw, bool):
        logger.warning(
            "Ignoring invalid boolean ANYSEARCH_MAX_RETRIES=%r; using %d.",
            raw,
            DEFAULT_MAX_RETRIES,
        )
        return DEFAULT_MAX_RETRIES
    if isinstance(raw, int):
        retries = raw
    elif isinstance(raw, str):
        try:
            retries = int(raw.strip())
        except ValueError:
            logger.warning(
                "Ignoring invalid ANYSEARCH_MAX_RETRIES=%r; using %d.",
                raw,
                DEFAULT_MAX_RETRIES,
            )
            return DEFAULT_MAX_RETRIES
    else:
        logger.warning(
            "Ignoring invalid ANYSEARCH_MAX_RETRIES=%r; using %d.",
            raw,
            DEFAULT_MAX_RETRIES,
        )
        return DEFAULT_MAX_RETRIES
    if retries < MIN_MAX_RETRIES:
        logger.warning(
            "Ignoring negative ANYSEARCH_MAX_RETRIES=%r; using %d.",
            raw,
            DEFAULT_MAX_RETRIES,
        )
        return DEFAULT_MAX_RETRIES
    if retries > MAX_MAX_RETRIES:
        logger.warning(
            "Clamping ANYSEARCH_MAX_RETRIES=%r to maximum %d.",
            raw,
            MAX_MAX_RETRIES,
        )
        return MAX_MAX_RETRIES
    return retries


def parse_retry_after(value: Any, *, now: float | None = None) -> float | None:
    """Parse an HTTP ``Retry-After`` header value into non-negative delay seconds."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        seconds = math.nan
    else:
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
        return None
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    ref = time.time() if now is None else now
    return max(0.0, dt.timestamp() - ref)


def post_with_retry(
    url: str,
    *,
    headers: dict[str, str],
    json_payload: dict[str, Any],
    timeout: float,
    max_retries: int,
) -> requests.Response:
    """Send a JSON ``POST`` with bounded backoff retries on HTTP 429 only."""
    deadline = time.monotonic() + timeout
    for attempt in range(max_retries + 1):
        req_timeout = timeout if attempt == 0 else deadline - time.monotonic()
        if req_timeout <= 0:
            raise requests.Timeout(f"Request timed out after {timeout:g}s")
        response = get_http_session().post(
            url,
            headers=headers,
            json=json_payload,
            timeout=req_timeout,
            allow_redirects=False,
        )
        if response.status_code != 429 or attempt >= max_retries:
            return response
        raw_headers = getattr(response, "headers", None)
        raw_ra = (
            raw_headers.get("Retry-After") or raw_headers.get("retry-after")
            if hasattr(raw_headers, "get")
            else None
        )
        retry_after = parse_retry_after(raw_ra)
        remaining = deadline - time.monotonic()
        if retry_after is not None and (
            retry_after > _MAX_RETRY_DELAY or retry_after >= remaining
        ):
            return response
        exp_delay = min(_MAX_RETRY_DELAY, _RETRY_BASE_DELAY * (2**attempt))
        base_delay = max(retry_after, exp_delay) if retry_after is not None else exp_delay
        sleep_seconds = base_delay + random.uniform(_RETRY_JITTER_MIN, _RETRY_JITTER_MAX)
        if sleep_seconds + 0.05 >= remaining:
            return response
        response.close()
        time.sleep(sleep_seconds)
    raise AssertionError("unreachable retry loop exit")


def _read_quoted_token(text: str, start: int) -> tuple[str, int] | None:
    quote = text[start]
    out: list[str] = []
    i = start + 1
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length and text[i + 1] in ("\\", quote):
            out.append(text[i + 1])
            i += 2
            continue
        if ch == quote:
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return None


def _parse_kv_pairs(text: str) -> dict[str, str] | None:
    params: dict[str, str] = {}
    i = 0
    length = len(text)
    while i < length:
        while i < length and text[i].isspace():
            i += 1
        if i >= length:
            break
        if text[i] == ",":
            i += 1
            continue

        if text[i] in ('"', "'"):
            parsed_key = _read_quoted_token(text, i)
            if parsed_key is None:
                logger.warning(
                    "Ignoring ANYSEARCH_PARAMS: unclosed quote; "
                    "use a JSON object or balanced quotes."
                )
                return None
            raw_key, i = parsed_key
            while i < length and text[i].isspace():
                i += 1
            if i >= length or text[i] != "=":
                if i < length and text[i] != ",":
                    logger.warning(
                        "Ignoring ANYSEARCH_PARAMS: unexpected trailing characters after "
                        "quoted key; use a JSON object or comma-separated key=value pairs."
                    )
                else:
                    logger.warning(
                        "Ignoring ANYSEARCH_PARAMS: segment %r is missing '='; "
                        "use a JSON object or quote values containing commas.",
                        raw_key,
                    )
                return None
            key = raw_key.strip()
        else:
            key_start = i
            while i < length and text[i] not in ("=", ","):
                i += 1
            if i >= length or text[i] != "=":
                logger.warning(
                    "Ignoring ANYSEARCH_PARAMS: segment %r is missing '='; "
                    "use a JSON object or quote values containing commas.",
                    text[key_start:i].strip(),
                )
                return None
            key = text[key_start:i].strip()

        if not key:
            logger.warning("Ignoring ANYSEARCH_PARAMS: empty key in segment.")
            return None

        i += 1
        while i < length and text[i].isspace():
            i += 1

        if i < length and text[i] in ('"', "'"):
            parsed_val = _read_quoted_token(text, i)
            if parsed_val is None:
                logger.warning(
                    "Ignoring ANYSEARCH_PARAMS: unclosed quote; "
                    "use a JSON object or balanced quotes."
                )
                return None
            value, i = parsed_val
            while i < length and text[i].isspace():
                i += 1
            if i < length and text[i] != ",":
                logger.warning(
                    "Ignoring ANYSEARCH_PARAMS: unexpected trailing characters after "
                    "quoted value; use a JSON object or comma-separated key=value pairs."
                )
                return None
            if i < length and text[i] == ",":
                i += 1
        else:
            val_start = i
            while i < length and text[i] != ",":
                i += 1
            value = text[val_start:i].strip()
            if i < length and text[i] == ",":
                i += 1

        params[key] = value

    if not params:
        logger.warning("Ignoring ANYSEARCH_PARAMS: no valid key=value pairs found.")
        return None
    return params


def _validate_json_params(params: dict[str, Any]) -> dict[str, Any] | None:
    try:
        json.dumps(params, allow_nan=False)
    except (TypeError, ValueError) as exc:
        logger.warning(
            "Ignoring non-JSON-serializable ANYSEARCH_PARAMS (%s).",
            exc,
        )
        return None
    return params


def parse_domain_params(raw: Mapping[str, Any] | str | None) -> dict[str, Any] | None:
    """Parse vertical-domain parameters from a mapping, JSON object, or k=v pairs."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return _validate_json_params(dict(raw)) if raw else None
    if not isinstance(raw, str):
        logger.warning("Ignoring unsupported ANYSEARCH_PARAMS type %s.", type(raw).__name__)
        return None

    text = raw.strip()
    if not text:
        return None

    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            logger.warning("Ignoring unparsable ANYSEARCH_PARAMS (%s).", exc)
            return None
        if not isinstance(parsed, dict) or not parsed:
            logger.warning("Ignoring ANYSEARCH_PARAMS: expected a non-empty JSON object.")
            return None
        return _validate_json_params(parsed)

    return _parse_kv_pairs(text)


def build_request_headers(api_key: str | None) -> dict[str, str]:
    """Build outbound HTTP headers for AnySearch API calls."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
        "X-Anysearch-Client": CLIENT_HEADER,
        "X-Anysearch-Agent": resolve_agent_header(),
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def redact_secret(text: str, secret: str | None) -> str:
    """Replace any accidental occurrence of the API key inside diagnostic text."""
    if not secret:
        return text
    for candidate in (secret, repr(secret)[1:-1]):
        if candidate and candidate in text:
            text = text.replace(candidate, "[REDACTED]")
    return text
