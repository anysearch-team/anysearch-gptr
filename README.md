<div align="center">
  <a href="https://www.anysearch.com"><img src="https://raw.githubusercontent.com/anysearch-team/anysearch-gptr/main/docs/assets/anysearch-logo.svg" alt="AnySearch logo" width="96"></a>
  <h1>gpt-researcher-anysearch</h1>
  <p>AnySearch web search and content extraction plugin for GPT Researcher (GPTR).</p>
  <p><a href="https://www.anysearch.com"><img src="https://img.shields.io/badge/AnySearch-AI_Search-485DC9.svg?logo=data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iMTIiIHZpZXdCb3g9IjAgMCAxMiAxMiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPGcgY2xpcC1wYXRoPSJ1cmwoI2NsaXAwXzQ4NzZfNzgwKSI+CjxwYXRoIGQ9Ik02IDguNUgzLjVWMy41SDguNVY2SDExVjFIMVYxMUg2VjguNVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSA4LjVIOC41VjExSDExVjguNVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik02IDguNUgzLjVWMTFINlY4LjVaIiBmaWxsPSJ3aGl0ZSIvPgo8cGF0aCBkPSJNMy41IDFIMVYzLjVIMy41VjFaIiBmaWxsPSJ3aGl0ZSIvPgo8cGF0aCBkPSJNOC41IDFIMy41VjMuNUg4LjVWMVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSAxSDguNVYzLjVIMTFWMVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSAzLjVIOC41VjZIMTFWMy41WiIgZmlsbD0id2hpdGUiLz4KPC9nPgo8ZGVmcz4KPGNsaXBQYXRoIGlkPSJjbGlwMF80ODc2Xzc4MCI+CjxyZWN0IHdpZHRoPSIxMCIgaGVpZ2h0PSIxMCIgZmlsbD0id2hpdGUiIHRyYW5zZm9ybT0idHJhbnNsYXRlKDEgMSkiLz4KPC9jbGlwUGF0aD4KPC9kZWZzPgo8L3N2Zz4K" alt="AnySearch AI Search"></a> <a href="https://pypi.org/project/gpt-researcher-anysearch/"><img src="https://img.shields.io/pypi/v/gpt-researcher-anysearch" alt="PyPI version"></a> <a href="#license"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a> <a href="https://github.com/assafelovic/gpt-researcher"><img src="https://img.shields.io/badge/GPT_Researcher-Plugin-0F766E" alt="GPT Researcher Plugin"></a></p>
  <p><strong>English</strong> | <a href="https://github.com/anysearch-team/anysearch-gptr/blob/main/README.zh-CN.md">简体中文</a></p>
</div>

`gpt-researcher-anysearch` connects [AnySearch](https://www.anysearch.com) to [GPT Researcher](https://github.com/assafelovic/gpt-researcher) through Python entry points. Install the package, set `RETRIEVER=anysearch`, and GPT Researcher routes searches through AnySearch with no changes to core code.

The package registers two entry points under the name `anysearch`:

| Entry point | Group | Endpoint | Compatibility |
| --- | --- | --- | --- |
| `anysearch` | `gpt_researcher.retrievers` | `POST /v1/search` | `gpt-researcher >= 0.16.1` (including `0.17.0`) |
| `anysearch` | `gpt_researcher.scrapers` | `POST /v1/extract` | `gpt-researcher` `main` / releases after `0.17.0` |

## Install

```bash
pip install gpt-researcher-anysearch
```

Direct Python imports (`AnySearchSearch`, `AnySearchScraper`) support `Python >= 3.11`. Running as a `gpt-researcher >= 0.16.1` entry-point plugin requires `Python >= 3.12` (on Python 3.11, unpinned `pip install gpt-researcher` resolves to `0.15.x`, which predates plugin entry points).

## Quick start

```bash
export RETRIEVER=anysearch
export ANYSEARCH_API_KEY="as_sk_your_key"   # optional for quick trials
```

Then run GPT Researcher as usual:

```python
from gpt_researcher import GPTResearcher

researcher = GPTResearcher(
    query="What changed in Python 3.13?",
    report_type="research_report",
)
```

Combine AnySearch with built-in retrievers:

```bash
export RETRIEVER=anysearch,duckduckgo
```

Optional page extraction (requires a `gpt-researcher` version that loads `gpt_researcher.scrapers` entry points, introduced on `main` after `0.17.0`):

```bash
export SCRAPER=anysearch
```

On PyPI `0.17.0`, keep the default scraper (or another built-in scraper) and use `RETRIEVER=anysearch`.

## API key

`ANYSEARCH_API_KEY` is optional to get started. Create an API key at [anysearch.com/console/api-keys](https://www.anysearch.com/console/api-keys) to raise rate limits and quotas under the **Free**, **Pro**, or **Enterprise** tiers.

| Tier | Rate limit | Quota |
| --- | --- | --- |
| Free | Up to 10 QPS | 1,000 calls per day |
| Pro | Up to 20 QPS | Credits never expire and stack |
| Enterprise | Enterprise-grade rate limit | Custom API call quota |

> **Concurrency note:** When `SCRAPER=anysearch` is enabled on the **Free** tier (up to 10 QPS) or keyless trials, GPT Researcher's default `MAX_SCRAPER_WORKERS=15` (`SCRAPER_RATE_LIMIT_DELAY=0.0`) can exceed the tier rate limit in a single scrape wave. The plugin retries transient `HTTP 429` responses automatically with `Retry-After` backoff and jitter; to reduce rate-limit contention upfront, set `MAX_SCRAPER_WORKERS=5` (`4` for keyless trials) or `SCRAPER_RATE_LIMIT_DELAY=0.15`.

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ANYSEARCH_API_KEY` | No | — | AnySearch API key sent as `Authorization: Bearer <key>` |
| `ANYSEARCH_TAG` | No | — | Vertical-domain tag, such as `finance.quote` or `code.doc` |
| `ANYSEARCH_PARAMS` | No | — | Parameters for `ANYSEARCH_TAG`, as a JSON object (`{"type":"stock"}`) or flat `key=value,key=value` pairs (use a JSON object or quote values containing commas, e.g. `symbols="AAPL,NVDA"`) |
| `ANYSEARCH_ZONE` | No | — | Region hint: `cn` or `intl` |
| `ANYSEARCH_LANGUAGE` | No | — | Language hint, such as `en` or `zh-CN` |
| `ANYSEARCH_FORMAT` | No | — | Optional result format: `json` or `markdown` (omitted by default so fields stay structured) |
| `ANYSEARCH_TIMEOUT` | No | `30` | Request timeout in seconds (must be a positive number) |
| `ANYSEARCH_MAX_RETRIES` | No | `3` | Bounded `HTTP 429` retries (`0..5`; set `0` to disable) |
| `ANYSEARCH_API_BASE_URL` | No | `https://api.anysearch.com` | Custom API base URL (`ANYSEARCH_BASE_URL` is accepted as a fallback alias) |

### Per-request overrides via `headers`

`AnySearchSearch` accepts per-request overrides through its `headers` mapping:

```python
from gpt_researcher_anysearch import AnySearchSearch

retriever = AnySearchSearch(
    query="Latest NVDA earnings",
    headers={
        "anysearch_api_key": "as_sk_your_key",
        "anysearch_tag": "finance.quote",
        "anysearch_params": {"type": "stock", "market": "US", "symbol": "NVDA"},
        "anysearch_zone": "intl",
        "anysearch_language": "en",
        "anysearch_format": "json",
        "anysearch_timeout": 15,
        "anysearch_max_retries": 3,
        "anysearch_api_base_url": "https://api.anysearch.com",
    },
)
```

These keys override the corresponding environment variables (`anysearch_base_url` is accepted as an alias for `anysearch_api_base_url`) and are consumed locally; they are never forwarded as outbound HTTP headers.

> **Note:** Upstream `gpt-researcher` releases through `0.18.1` (`main`) do not forward `headers` when instantiating non-MCP web retrievers across `conduct_research()`, `quick_search()`, and `DeepResearchSkill`, and `AnySearchScraper` does not accept `headers`. When running full `GPTResearcher` workflows, configure `RETRIEVER=anysearch` and `ANYSEARCH_*` via environment variables.

### Vertical domain example

```bash
export RETRIEVER=anysearch
export ANYSEARCH_TAG=finance.quote
export ANYSEARCH_PARAMS='{"type": "stock", "market": "US", "symbol": "NVDA"}'
```

## Behavior

- **Two-stage fetch & inline structured results.** Web search hits return `title`, `href`, and `body` summaries (`content` preferred over `snippet`) for two-stage scraping. URL-less vertical-domain cards (`url=""`, such as `finance.quote`, `finance.fundamental`, `finance.calendar`, `finance.news`, `finance.screen`, `cybersecurity.asset`, `cybersecurity.threat_intel`, and structured `ip.patent` rows) receive a deterministic `urn:anysearch:<tag>:<digest>` identifier plus `raw_content` so GPT Researcher ingests them directly as prefetched context without attempting to scrape a missing URL.
- **Cache friendly (`cacheable = True`).** All settings are stored on the retriever instance during initialization so GPT Researcher's opt-in disk cache keys results by configuration digest.
- **Result limit clamping.** `max_results` is clamped to `1..10`. Non-positive values return `[]` without making an HTTP call.
- **Bounded `HTTP 429` retry.** Retries only `HTTP 429` up to `ANYSEARCH_MAX_RETRIES` times (default `3`, range `0..5`), honoring `Retry-After` with exponential backoff and random jitter within `ANYSEARCH_TIMEOUT`. `HTTP 401`, `402`, `403`, and other statuses are never retried.
- **Graceful failure handling.** Network errors, timeouts, HTTP errors, invalid JSON, non-zero business codes, and HTTP 200 soft failures (`error_code` set) log a warning, record `last_error` / `last_request_id`, and return `[]` (or `("", [], "")` with `failure_reason` for the scraper) instead of aborting a research run. API keys are redacted from diagnostic messages.
- **`query_domains`.** Accepted for constructor parity and ignored with a warning because `/v1/search` has no site-restriction parameter.
- **Outbound headers & session isolation.** Sends `X-Anysearch-Client: sdk/<version>`, `X-Anysearch-Agent: gpt-researcher[/<gptr-version>]`, and `User-Agent: gpt-researcher-anysearch/<version>`. Arbitrary caller HTTP headers are not forwarded, cookies and automatic `POST` redirects are disabled, and host `~/.netrc` credential injection is blocked.

## Direct Python usage

```python
from gpt_researcher_anysearch import AnySearchScraper, AnySearchSearch

retriever = AnySearchSearch("latest Python 3.13 release notes", api_key="as_sk_your_key")
for item in retriever.search(max_results=5):
    print(item["href"], "-", item["title"])

content, image_urls, title = AnySearchScraper(
    "https://example.com",
    api_key="as_sk_your_key",
).scrape()
print(title, len(content))
```

## Supported extract formats

`AnySearchScraper` calls `POST /v1/extract` on public HTTP(S) URLs and returns Markdown text. It supports HTML/XHTML, text-based PDF, plain text, Markdown, JSON, XML (RSS/Atom/sitemaps), CSV/TSV, YAML, and wiki text. Scanned or encrypted PDFs, Office files, images, audio/video, and other binary formats are not supported.

Inside `GPTResearcher` (`SCRAPER=anysearch`), upstream `Scraper.get_scraper()` routes explicit `.pdf`-suffixed URLs and `arxiv.org` links to its built-in `PDFScraper` and `ArxivScraper` before invoking custom scrapers; extensionless PDF download links and direct `AnySearchScraper` calls still go through AnySearch `/v1/extract`.

## Development

```bash
python -m pip install -e ".[dev]" build twine
ruff check .
pytest -v
python -m build && twine check --strict dist/*
```

Opt-in live API smoke tests:

```bash
ANYSEARCH_LIVE_TESTS=1 pytest -k live -v
```

API reference: [AnySearch API Endpoints](https://www.anysearch.com/docs/api-endpoints).

## License

MIT License. See [LICENSE](https://github.com/anysearch-team/anysearch-gptr/blob/main/LICENSE).
