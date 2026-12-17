"""Fetch Help Center articles via the Zendesk API and normalise them to Markdown."""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as to_md
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger("scraper")

BASE_URL = "https://support.optisigns.com"
API_URL = f"{BASE_URL}/api/v2/help_center/en-us/articles.json"
NOISE_TAGS = ["script", "style", "nav", "footer", "header", "aside",
              "iframe", "noscript", "form", "button", "svg"]


@dataclass(frozen=True)
class Doc:
    article_id: str
    slug: str
    title: str
    url: str
    updated_at: str
    markdown: str
    content_hash: str

    @property
    def filename(self) -> str:
        return f"{self.slug}.md"


def slugify(title: str, article_id: str | int) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:60].strip("-")
    return f"{base}-{article_id}" if base else str(article_id)


def html_to_markdown(html: str) -> str:
    """Strip page chrome, keep headings / code blocks / links (relative links untouched)."""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(NOISE_TAGS):
        tag.decompose()
    text = to_md(str(soup), heading_style="ATX", bullets="-")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def article_to_doc(a: dict) -> Doc | None:
    body = html_to_markdown(a.get("body") or "")
    if not body:
        return None
    title = (a.get("title") or "").strip()
    url = a.get("html_url") or f"{BASE_URL}/hc/en-us/articles/{a['id']}"
    # "Article URL:" line lets the assistant cite it exactly as the system prompt expects.
    markdown = f"# {title}\n\nArticle URL: {url}\n\n{body}\n"
    content_hash = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
    return Doc(
        article_id=str(a["id"]),
        slug=slugify(title, a["id"]),
        title=title,
        url=url,
        updated_at=a.get("updated_at") or "",
        markdown=markdown,
        content_hash=content_hash,
    )


def _session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=5, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = "kb-sync/1.0"
    return s


def fetch_articles(max_articles: int = 0, session: requests.Session | None = None) -> list[Doc]:
    s = session or _session()
    url, docs = f"{API_URL}?per_page=100", []
    while url:
        r = s.get(url, timeout=30)
        r.raise_for_status()
        data = r.json()
        for a in data.get("articles", []):
            if a.get("draft"):
                continue
            doc = article_to_doc(a)
            if doc:
                docs.append(doc)
        if max_articles and len(docs) >= max_articles:
            return docs[:max_articles]
        url = data.get("next_page")
    log.info("fetched %d articles", len(docs))
    return docs
