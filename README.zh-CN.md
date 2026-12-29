<div align="center">
  <a href="https://www.anysearch.com"><img src="https://raw.githubusercontent.com/anysearch-team/anysearch-gptr/main/docs/assets/anysearch-logo.svg" alt="AnySearch Logo" width="96"></a>
  <h1>gpt-researcher-anysearch</h1>
  <p>面向 GPT Researcher（GPTR）的 AnySearch 网页搜索与内容提取插件。</p>
  <p><a href="https://www.anysearch.com"><img src="https://img.shields.io/badge/AnySearch-AI_Search-485DC9.svg?logo=data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTIiIGhlaWdodD0iMTIiIHZpZXdCb3g9IjAgMCAxMiAxMiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPGcgY2xpcC1wYXRoPSJ1cmwoI2NsaXAwXzQ4NzZfNzgwKSI+CjxwYXRoIGQ9Ik02IDguNUgzLjVWMy41SDguNVY2SDExVjFIMVYxMUg2VjguNVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSA4LjVIOC41VjExSDExVjguNVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik02IDguNUgzLjVWMTFINlY4LjVaIiBmaWxsPSJ3aGl0ZSIvPgo8cGF0aCBkPSJNMy41IDFIMVYzLjVIMy41VjFaIiBmaWxsPSJ3aGl0ZSIvPgo8cGF0aCBkPSJNOC41IDFIMy41VjMuNUg4LjVWMVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSAxSDguNVYzLjVIMTFWMVoiIGZpbGw9IndoaXRlIi8+CjxwYXRoIGQ9Ik0xMSAzLjVIOC41VjZIMTFWMy41WiIgZmlsbD0id2hpdGUiLz4KPC9nPgo8ZGVmcz4KPGNsaXBQYXRoIGlkPSJjbGlwMF80ODc2Xzc4MCI+CjxyZWN0IHdpZHRoPSIxMCIgaGVpZ2h0PSIxMCIgZmlsbD0id2hpdGUiIHRyYW5zZm9ybT0idHJhbnNsYXRlKDEgMSkiLz4KPC9jbGlwUGF0aD4KPC9kZWZzPgo8L3N2Zz4K" alt="AnySearch AI Search"></a> <a href="https://pypi.org/project/gpt-researcher-anysearch/"><img src="https://img.shields.io/pypi/v/gpt-researcher-anysearch" alt="PyPI 版本"></a> <a href="#许可证"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT 许可证"></a> <a href="https://github.com/assafelovic/gpt-researcher"><img src="https://img.shields.io/badge/GPT_Researcher-Plugin-0F766E" alt="GPT Researcher 插件"></a></p>
  <p><a href="https://github.com/anysearch-team/anysearch-gptr/blob/main/README.md">English</a> | <strong>简体中文</strong></p>
</div>

`gpt-researcher-anysearch` 通过 Python entry point 将 [AnySearch](https://www.anysearch.com) 接入 [GPT Researcher](https://github.com/assafelovic/gpt-researcher)。安装包后配置 `RETRIEVER=anysearch`，无需改动 GPT Researcher 源码即可使用。

本包在 `anysearch` 名称下注册了两个入口：

| 入口名 | Entry Point 组 | 调用接口 | 兼容版本 |
| --- | --- | --- | --- |
| `anysearch` | `gpt_researcher.retrievers` | `POST /v1/search` | `gpt-researcher >= 0.16.1`（含 `0.17.0`） |
| `anysearch` | `gpt_researcher.scrapers` | `POST /v1/extract` | `gpt-researcher` `main` 及 `0.17.0` 之后版本 |

## 安装

```bash
pip install gpt-researcher-anysearch
```

直接作为 Python SDK 导入（`AnySearchSearch`、`AnySearchScraper`）支持 `Python >= 3.11`；搭配 `gpt-researcher >= 0.16.1` 作为 entry-point 插件运行时需使用 `Python >= 3.12`（在 Python 3.11 下执行未锁版本的 `pip install gpt-researcher` 会回退安装不支持插件机制的 `0.15.x`）。

## 快速开始

```bash
export RETRIEVER=anysearch
export ANYSEARCH_API_KEY="as_sk_your_key"   # 可选，配置后提升限流与配额
```

按原有方式运行 GPT Researcher：

```python
from gpt_researcher import GPTResearcher

researcher = GPTResearcher(
    query="Python 3.13 有哪些主要变化？",
    report_type="research_report",
)
```

也可以与内置检索器组合使用：

```bash
export RETRIEVER=anysearch,duckduckgo
```

如果使用的 `gpt-researcher` 版本支持加载 `gpt_researcher.scrapers` 插件（`0.17.0` 之后的 `main` 分支已合入），可同时启用 AnySearch 网页提取：

```bash
export SCRAPER=anysearch
```

在 PyPI `0.17.0` 上，请保持默认或内置 scraper，只配置 `RETRIEVER=anysearch`。

## API Key 与套餐

初始体验不强制配置 `ANYSEARCH_API_KEY`。前往 [anysearch.com/console/api-keys](https://www.anysearch.com/console/api-keys) 创建 Key 后，可按 **Free**、**Pro** 或 **Enterprise** 档位获得更高并发与配额：

| 档位 | 速率上限 | 调用额度 |
| --- | --- | --- |
| Free | 最高 10 QPS | 每日 1,000 次 |
| Pro | 最高 20 QPS | 额度永久有效、可叠加 |
| Enterprise | 企业级并发限制 | 按需定制额度 |

> **并发提示：** 在 **Free** 档（最高 10 QPS）或无 Key 试用下启用 `SCRAPER=anysearch` 时，GPT Researcher 默认的 `MAX_SCRAPER_WORKERS=15`（`SCRAPER_RATE_LIMIT_DELAY=0.0`）可能在同一轮并发抓取中触发限流。插件已内置基于 `Retry-After` 与随机抖动的有界 `HTTP 429` 退避重试；如需提前降低并发争用，可配置 `MAX_SCRAPER_WORKERS=5`（无 Key 试用建议 `4`）或 `SCRAPER_RATE_LIMIT_DELAY=0.15`。

## 环境变量

| 变量名 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `ANYSEARCH_API_KEY` | 否 | — | API Key，以 `Authorization: Bearer <key>` 发送 |
| `ANYSEARCH_TAG` | 否 | — | 垂类标签，如 `finance.quote`、`code.doc` |
| `ANYSEARCH_PARAMS` | 否 | — | 垂类参数，支持 JSON 对象（`{"type":"stock"}`）或 `key=value,key=value`（参数值含逗号时请改用 JSON 对象或加引号，如 `symbols="AAPL,NVDA"`） |
| `ANYSEARCH_ZONE` | 否 | — | 区域提示：`cn` 或 `intl` |
| `ANYSEARCH_LANGUAGE` | 否 | — | 语言提示，如 `zh-CN`、`en` |
| `ANYSEARCH_FORMAT` | 否 | — | 可选返回格式：`json` 或 `markdown`（默认不传，保持字段结构化） |
| `ANYSEARCH_TIMEOUT` | 否 | `30` | 请求超时秒数（须为正数） |
| `ANYSEARCH_MAX_RETRIES` | 否 | `3` | `HTTP 429` 有界重试次数（`0..5`，设为 `0` 关闭重试） |
| `ANYSEARCH_API_BASE_URL` | 否 | `https://api.anysearch.com` | 自定义 API 地址（兼容回退别名 `ANYSEARCH_BASE_URL`） |

### 通过 `headers` 按请求覆盖配置

`AnySearchSearch` 支持在直接实例化时通过 `headers` 字典按请求覆盖环境变量，无需修改全局环境：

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

上述键会覆盖同名环境变量（`anysearch_base_url` 可作为 `anysearch_api_base_url` 的别名），仅在本地读取，不会作为 HTTP 请求头透传至 AnySearch。

> **注意：** 上游 `gpt-researcher`（`<= 0.18.1` / `main`）在 `conduct_research()`、`quick_search()` 及 `DeepResearchSkill` 中实例化非 MCP 网页检索器时未透传 `headers`，且 `AnySearchScraper` 不接收 `headers`。运行 `GPTResearcher` 全流程时，请通过 `RETRIEVER=anysearch` 与 `ANYSEARCH_*` 环境变量配置。

### 垂类搜索示例

```bash
export RETRIEVER=anysearch
export ANYSEARCH_TAG=finance.quote
export ANYSEARCH_PARAMS='{"type": "stock", "market": "US", "symbol": "NVDA"}'
```

## 运行行为

- **两阶段抓取与结构化垂类直通**：网页检索结果返回 `title`、`href` 与 `body` 摘要（优先取 `content`，回退 `snippet`），由 GPT Researcher 后续通过 scraper 拉取正文；对于服务端合法返回 `url=""` 的结构化垂类卡片（如 `finance.quote`、`finance.fundamental`、`finance.calendar`、`finance.news`、`finance.screen`、`cybersecurity.asset`、`cybersecurity.threat_intel` 及部分 `ip.patent` 条目），插件会补充确定性的 `urn:anysearch:<tag>:<digest>` 标识与 `raw_content`，使 GPT Researcher 免抓网页直接作为预取上下文进入研究流程。
- **支持磁盘缓存（`cacheable = True`）**：全部配置在 `__init__` 中固化到实例属性，兼容 GPT Researcher 可选缓存的摘要键机制。
- **结果数量限制**：`max_results` 自动限制在 `1..10`；传入 `<= 0` 时直接返回 `[]`，不发起网络请求。
- **`HTTP 429` 有界重试**：仅对 `HTTP 429` 执行最多 `ANYSEARCH_MAX_RETRIES` 次（默认 `3`，范围 `0..5`）重试，遵循 `Retry-After` 并叠加指数退避与随机抖动，总耗时受 `ANYSEARCH_TIMEOUT` 约束；`HTTP 401`、`402`、`403` 及其他状态码不会重试。
- **容错降级**：网络异常、超时、HTTP 错误、非 JSON 响应、业务错误码以及 HTTP 200 软失败（带 `error_code`）都会记录警告并更新 `last_error` / `last_request_id`，检索器返回 `[]`，抓取器返回 `("", [], "")` 并写入 `failure_reason`，不中断整轮研究任务。日志与诊断信息会对 API Key 脱敏。
- **`query_domains` 处理**：接口保留该参数以兼容框架调用；因 `/v1/search` 不支持站点过滤，传入时会记录警告并忽略。
- **请求头与会话隔离**：仅发送 `X-Anysearch-Client: sdk/<version>`、`X-Anysearch-Agent: gpt-researcher[/<gptr版本>]` 与 `User-Agent: gpt-researcher-anysearch/<version>`，不透传调用方无关请求头，同时禁用 Cookie、`POST` 自动重定向以及宿主机 `~/.netrc` 凭据注入。

## 直接调用示例

```python
from gpt_researcher_anysearch import AnySearchScraper, AnySearchSearch

retriever = AnySearchSearch("Python 3.13 release notes", api_key="as_sk_your_key")
for item in retriever.search(max_results=5):
    print(item["href"], "-", item["title"])

content, image_urls, title = AnySearchScraper(
    "https://example.com",
    api_key="as_sk_your_key",
).scrape()
print(title, len(content))
```

## 网页提取支持范围

`AnySearchScraper` 调用 `POST /v1/extract` 提取公开 HTTP(S) 页面正文并返回 Markdown。支持 HTML/XHTML、文本型 PDF、纯文本、Markdown、JSON、XML（含 RSS/Atom/Sitemap）、CSV/TSV、YAML 与 wiki 文本；不支持扫描或加密 PDF、Office 文档、图片、音视频及其他二进制格式。

在 `GPTResearcher` 中启用 `SCRAPER=anysearch` 时，上游 `Scraper.get_scraper()` 会将显式 `.pdf` 后缀链接和 `arxiv.org` 链接优先路由给内置 `PDFScraper` 与 `ArxivScraper`，不会走自定义 scraper（无 `.pdf` 后缀的论文下载链接及直接调用 `AnySearchScraper` 仍正常走 AnySearch `/v1/extract`）。

## 本地开发

```bash
python -m pip install -e ".[dev]" build twine
ruff check .
pytest -v
python -m build && twine check --strict dist/*
```

如需运行真实接口冒烟测试：

```bash
ANYSEARCH_LIVE_TESTS=1 pytest -k live -v
```

接口文档见 [AnySearch API Endpoints](https://www.anysearch.com/docs/api-endpoints)。

## 许可证

MIT 许可证，详见 [LICENSE](https://github.com/anysearch-team/anysearch-gptr/blob/main/LICENSE)。
