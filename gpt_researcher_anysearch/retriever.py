"""AnySearch retriever plugin for GPT Researcher."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

import requests

from ._client import (
    DEFAULT_MAX_RESULTS,
    MAX_RESULTS,
    MIN_RESULTS,
    build_request_headers,
    is_success_code,
    is_valid_http_url,
    parse_domain_params,
    post_with_retry,
    redact_secret,
    resolve_api_key,
    resolve_base_url,
    resolve_max_retries,
    resolve_timeout,
)

logger = logging.getLogger(__name__)

_VALID_ZONES = frozenset(("cn", "intl"))
_VALID_FORMATS = frozenset(("json", "markdown"))
_INLINE_TAG_RE = re.compile(r"^[0-9A-Za-z._-]+$")


def _read_str_setting(
    explicit: str | None,
    headers: Mapping[str, Any] | None,
    header_key: str,
    env_key: str,
) -> str | None:
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    if isinstance(headers, Mapping):
        header_val = headers.get(header_key)
        if isinstance(header_val, str) and header_val.strip():
            return header_val.strip()
    env_val = os.environ.get(env_key)
    if isinstance(env_val, str) and env_val.strip():
        return env_val.strip()
    return None


def _parse_zone(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.lower()
    if value not in _VALID_ZONES:
        logger.warning("Ignoring invalid ANYSEARCH_ZONE=%r; expected 'cn' or 'intl'.", raw)
        return None
    return value


def _parse_format(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.lower()
    if value not in _VALID_FORMATS:
        logger.warning("Ignoring invalid ANYSEARCH_FORMAT=%r; expected 'json' or 'markdown'.", raw)
        return None
    return value


def _clamp_max_results(max_results: Any) -> int | None:
    if isinstance(max_results, bool):
        return DEFAULT_MAX_RESULTS
    try:
        count = int(max_results)
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_MAX_RESULTS
    if count <= 0:
        return None
    return max(MIN_RESULTS, min(count, MAX_RESULTS))


def _pick_body(result: Mapping[str, Any]) -> str:
    for field in ("content", "snippet"):
        value = result.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _pick_structured_body(result: Mapping[str, Any]) -> str:
    body = _pick_body(result)
    if body:
        return body
    metadata = result.get("metadata")
    if isinstance(metadata, str) and metadata.strip():
        return metadata.strip()
    if isinstance(metadata, Mapping) and metadata:
        return json.dumps(dict(metadata), ensure_ascii=False, sort_keys=True)
    return ""


def _build_inline_href(tag: str | None, title: str, body: str) -> str:
    scope = tag if tag and _INLINE_TAG_RE.match(tag) else "structured"
    digest = hashlib.sha256(f"{tag or ''}\0{title}\0{body}".encode()).hexdigest()[:12]
    return f"urn:anysearch:{scope}:{digest}"


def _build_inline_raw_content(
    title: str,
    body: str,
    item: Mapping[str, Any],
    tag: str | None,
) -> str:
    parts: list[str] = []
    if title:
        parts.append(f"Title: {title}")
    meta_items: list[str] = []
    if tag:
        meta_items.append(f"tag={tag}")
    published = item.get("published_at")
    if isinstance(published, str):
        pub_text = published.strip()
        if pub_text and pub_text.lower() != "unknown":
            meta_items.append(f"published_at={pub_text}")
    if meta_items:
        parts.append(f"Source: AnySearch ({', '.join(meta_items)})")
    raw_snippet = item.get("snippet")
    snippet = raw_snippet.strip() if isinstance(raw_snippet, str) else ""
    if snippet and snippet not in body:
        parts.append(f"Summary: {snippet}")
    parts.append(body)
    return "\n\n".join(parts)


class _RequiresScrapingDescriptor:
    """Return ``True`` on the class/untagged searches and ``False`` when inline cards apply."""

    def __get__(
        self,
        instance: AnySearchSearch | None,
        owner: type[AnySearchSearch] | None = None,
    ) -> bool:
        del owner
        if instance is None:
            return True
        return not (bool(instance.tag) or instance._has_inline_results)


class AnySearchSearch:
    """AnySearch API retriever registered under ``gpt_researcher.retrievers``."""

    #: Web search results carry summaries rather than full page bodies, while
    #: URL-less vertical-domain cards already contain inline structured data.
    requires_scraping = _RequiresScrapingDescriptor()

    #: All settings are read onto ``self`` during initialization so GPT
    #: Researcher's opt-in disk cache hashes the complete configuration.
    cacheable = True

    def __init__(
        self,
        query: str,
        headers: Mapping[str, Any] | None = None,
        query_domains: Sequence[str] | None = None,
        *,
        api_key: str | None = None,
        tag: str | None = None,
        params: Mapping[str, Any] | str | None = None,
        zone: str | None = None,
        language: str | None = None,
        format: str | None = None,
        base_url: str | None = None,
        timeout: float | int | str | None = None,
        max_retries: int | str | None = None,
        **kwargs: Any,
    ) -> None:
        del kwargs  # Accept framework extras (e.g. websocket, researcher) for parity.
        self.query = query
        self.query_domains = list(query_domains) if query_domains else None
        self.api_key = resolve_api_key(headers, api_key=api_key)
        self.base_url = resolve_base_url(base_url, headers=headers)
        self.tag = _read_str_setting(tag, headers, "anysearch_tag", "ANYSEARCH_TAG")

        raw_params: Mapping[str, Any] | str | None = params
        if raw_params is None and isinstance(headers, Mapping):
            header_params = headers.get("anysearch_params")
            if isinstance(header_params, (Mapping, str)):
                raw_params = header_params
        if raw_params is None:
            raw_params = os.environ.get("ANYSEARCH_PARAMS")
        self.params = parse_domain_params(raw_params)

        self.zone = _parse_zone(
            _read_str_setting(zone, headers, "anysearch_zone", "ANYSEARCH_ZONE")
        )
        self.language = _read_str_setting(
            language, headers, "anysearch_language", "ANYSEARCH_LANGUAGE"
        )
        # Default to None so the API returns clean JSON fields without wrapping
        # content in Markdown list/heading headers.
        self.format = _parse_format(
            _read_str_setting(format, headers, "anysearch_format", "ANYSEARCH_FORMAT")
        )
        self.timeout = resolve_timeout(timeout, headers=headers)
        self.max_retries = resolve_max_retries(max_retries, headers=headers)

        self._has_inline_results: bool = False
        self.last_request_id: str | None = None
        self.last_error: str | None = None

        if self.query_domains:
            logger.warning(
                "AnySearch /v1/search has no site-restriction parameter; "
                "ignoring query_domains=%r.",
                self.query_domains,
            )

    def _build_payload(self, count: int) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query": self.query.strip(),
            "max_results": count,
        }
        if self.tag:
            payload["tag"] = self.tag
        if self.params:
            payload["params"] = self.params
        if self.zone:
            payload["zone"] = self.zone
        if self.language:
            payload["language"] = self.language
        if self.format:
            payload["format"] = self.format
        return payload

    def _fail(self, message: str) -> list[dict[str, str]]:
        safe = redact_secret(message, self.api_key)
        self.last_error = safe
        logger.warning(safe)
        return []

    def _format_error_details(self, envelope: Any, fallback: str) -> str:
        if not isinstance(envelope, dict):
            return fallback
        parts: list[str] = []
        error_code = str(envelope.get("error_code") or "").strip()
        if error_code:
            parts.append(f"error_code={error_code}")
        detail = str(envelope.get("error_message") or envelope.get("message") or "").strip()
        if detail and detail.lower() != "success":
            parts.append(detail)
        request_id = str(envelope.get("request_id") or "").strip()
        if request_id:
            parts.append(f"request_id={request_id}")
        return "; ".join(parts) if parts else fallback

    def _record_request_id(self, envelope: Any) -> None:
        if isinstance(envelope, dict):
            request_id = envelope.get("request_id")
            if isinstance(request_id, str) and request_id.strip():
                self.last_request_id = request_id.strip()

    def search(self, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict[str, str]]:
        """Query AnySearch ``POST /v1/search`` and return normalized results."""
        self._has_inline_results = False
        self.last_request_id = None
        self.last_error = None

        if not isinstance(self.query, str) or not self.query.strip():
            return []

        count = _clamp_max_results(max_results)
        if count is None:
            return []

        try:
            response = post_with_retry(
                f"{self.base_url}/v1/search",
                headers=build_request_headers(self.api_key),
                json_payload=self._build_payload(count),
                timeout=self.timeout,
                max_retries=self.max_retries,
            )
        except requests.Timeout:
            return self._fail(f"AnySearch search request timed out after {self.timeout:g}s.")
        except (requests.RequestException, UnicodeError) as exc:
            return self._fail(f"AnySearch search request failed: {exc}")

        is_2xx = 200 <= response.status_code < 300

        try:
            envelope = response.json()
        except ValueError:
            if not is_2xx:
                return self._fail(f"AnySearch HTTP error {response.status_code}.")
            return self._fail("AnySearch returned a non-JSON response.")

        self._record_request_id(envelope)

        if not is_2xx:
            status = response.status_code
            detail = self._format_error_details(envelope, f"HTTP {status}")
            if status in (401, 403):
                return self._fail(
                    f"AnySearch authentication failed (HTTP {status}): {detail}. "
                    "Check ANYSEARCH_API_KEY."
                )
            if status == 402:
                return self._fail(f"AnySearch quota exceeded (HTTP 402): {detail}.")
            if status == 429:
                return self._fail(f"AnySearch rate limit exceeded (HTTP 429): {detail}.")
            return self._fail(f"AnySearch HTTP error {status}: {detail}.")

        if not isinstance(envelope, dict):
            return self._fail("AnySearch returned an unexpected response shape.")

        code = envelope.get("code", 0)
        if not is_success_code(code):
            detail = self._format_error_details(envelope, "unknown error")
            return self._fail(f"AnySearch API error (code={code}): {detail}.")

        data = envelope.get("data")
        if data is None:
            results: Any = []
        elif not isinstance(data, dict):
            return self._fail("AnySearch returned a malformed data payload.")
        else:
            results = data.get("results")
            if results is None:
                results = []
            elif not isinstance(results, list):
                return self._fail("AnySearch returned a malformed results payload.")

        normalized: list[dict[str, str]] = []
        for item in results:
            if not isinstance(item, Mapping):
                continue
            raw_url = item.get("url")
            if not isinstance(raw_url, str):
                continue
            raw_title = item.get("title")
            title = raw_title.strip() if isinstance(raw_title, str) else ""
            stripped_url = raw_url.strip()
            if stripped_url:
                if not is_valid_http_url(stripped_url):
                    continue
                normalized.append(
                    {
                        "title": title,
                        "href": stripped_url,
                        "body": _pick_body(item),
                    }
                )
            else:
                body = _pick_structured_body(item)
                if not body:
                    continue
                self._has_inline_results = True
                normalized.append(
                    {
                        "title": title,
                        "href": _build_inline_href(self.tag, title, body),
                        "body": body,
                        "raw_content": _build_inline_raw_content(
                            title, body, item, self.tag
                        ),
                    }
                )
            if len(normalized) >= count:
                break

        soft_error_code = str(envelope.get("error_code") or "").strip()
        if soft_error_code:
            detail = self._format_error_details(envelope, soft_error_code)
            message = redact_secret(
                f"AnySearch returned a soft failure ({detail}).",
                self.api_key,
            )
            if not normalized:
                self.last_error = message
            logger.warning(message)

        return normalized
