"""AnySearch page-extraction scraper plugin for GPT Researcher."""

from __future__ import annotations

import logging
from typing import Any

import requests

from ._client import (
    build_request_headers,
    is_success_code,
    is_valid_http_url,
    post_with_retry,
    redact_secret,
    resolve_api_key,
    resolve_base_url,
    resolve_max_retries,
    resolve_timeout,
)

logger = logging.getLogger(__name__)


class AnySearchScraper:
    """AnySearch ``/v1/extract`` scraper registered under ``gpt_researcher.scrapers``."""

    def __init__(
        self,
        link: str,
        session: Any = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | int | str | None = None,
        max_retries: int | str | None = None,
    ) -> None:
        self.link = link
        self.session = session
        self.failure_reason: str | None = None
        self.last_request_id: str | None = None
        self.api_key = resolve_api_key(api_key=api_key)
        self.base_url = resolve_base_url(base_url)
        self.timeout = resolve_timeout(timeout)
        self.max_retries = resolve_max_retries(max_retries)

    def _fail(self, reason: str, message: str, *, title: str = "") -> tuple[str, list[str], str]:
        self.failure_reason = reason
        logger.warning(redact_secret(message, self.api_key))
        return "", [], title

    def _status_reason(self, status_code: int, envelope: Any) -> str:
        if isinstance(envelope, dict):
            error_code = str(envelope.get("error_code") or "").strip()
            if error_code:
                return error_code.upper()
        if status_code in (401, 403):
            return "AUTH_ERROR"
        if status_code == 402:
            return "QUOTA_EXCEEDED"
        if status_code == 429:
            return "RATE_LIMITED"
        return "HTTP_ERROR"

    def _format_detail(self, envelope: Any, fallback: str) -> str:
        if not isinstance(envelope, dict):
            return fallback
        parts: list[str] = []
        detail = str(envelope.get("error_message") or envelope.get("message") or "").strip()
        if detail and detail.lower() != "success":
            parts.append(detail)
        request_id = str(envelope.get("request_id") or "").strip()
        if request_id:
            parts.append(f"request_id={request_id}")
        return "; ".join(parts) if parts else fallback

    def scrape(self) -> tuple[str, list[str], str]:
        """Extract page content through AnySearch ``POST /v1/extract``."""
        self.failure_reason = None
        self.last_request_id = None

        if not is_valid_http_url(self.link):
            return self._fail(
                "INVALID_URL",
                f"Skipping invalid URL for AnySearch extract: {self.link!r}",
            )

        target_url = self.link.strip()

        try:
            response = post_with_retry(
                f"{self.base_url}/v1/extract",
                headers=build_request_headers(self.api_key),
                # /v1/extract strictly accepts only the single "url" key.
                json_payload={"url": target_url},
                timeout=self.timeout,
                max_retries=self.max_retries,
            )
        except requests.Timeout:
            return self._fail(
                "TIMEOUT",
                f"AnySearch extract timed out after {self.timeout:g}s for {target_url}.",
            )
        except (requests.RequestException, UnicodeError) as exc:
            return self._fail(
                "REQUEST_ERROR",
                f"AnySearch extract request failed for {target_url}: {exc}",
            )

        is_2xx = 200 <= response.status_code < 300

        try:
            envelope = response.json()
        except ValueError:
            if not is_2xx:
                reason = self._status_reason(response.status_code, None)
                return self._fail(
                    reason,
                    f"AnySearch extract HTTP error {response.status_code} for {target_url}.",
                )
            return self._fail(
                "INVALID_RESPONSE",
                f"AnySearch extract returned a non-JSON response for {target_url}.",
            )

        if isinstance(envelope, dict):
            request_id = envelope.get("request_id")
            if isinstance(request_id, str) and request_id.strip():
                self.last_request_id = request_id.strip()

        if not is_2xx:
            reason = self._status_reason(response.status_code, envelope)
            detail = self._format_detail(envelope, f"HTTP {response.status_code}")
            return self._fail(
                reason,
                f"AnySearch extract failed for {target_url} "
                f"(HTTP {response.status_code}): {detail}.",
            )

        if not isinstance(envelope, dict):
            return self._fail(
                "EXTRACT_FAILED",
                f"AnySearch extract returned an unexpected response shape for {target_url}.",
            )

        code = envelope.get("code", 0)
        if not is_success_code(code):
            error_code = str(envelope.get("error_code") or "").strip()
            reason = error_code.upper() if error_code else "EXTRACT_FAILED"
            detail = self._format_detail(envelope, f"code={code}")
            return self._fail(
                reason,
                f"AnySearch extract error for {target_url} (code={code}): {detail}.",
            )

        data = envelope.get("data")
        if not isinstance(data, dict):
            return self._fail(
                "EXTRACT_FAILED",
                f"AnySearch extract returned a malformed data payload for {target_url}.",
            )

        raw_title = data.get("title")
        title = raw_title.strip() if isinstance(raw_title, str) else ""
        raw_content = data.get("content")
        content = raw_content if isinstance(raw_content, str) else ""

        if not content.strip():
            soft_error_code = str(envelope.get("error_code") or "").strip()
            reason = soft_error_code.upper() if soft_error_code else "EMPTY_CONTENT"
            return self._fail(
                reason,
                f"AnySearch extract returned empty content for {target_url}.",
                title=title,
            )

        return content, [], title
