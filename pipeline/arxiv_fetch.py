from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
API = "https://export.arxiv.org/api/query"
USER_AGENT = "papers-with-jepa/0.1 (research index; polite arxiv client)"

ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?$")


def normalize_arxiv_id(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("http"):
        raw = raw.rstrip("/").split("/")[-1]
    if raw.startswith("arxiv:"):
        raw = raw.split(":", 1)[1]
    m = ID_RE.search(raw.replace("/", ""))
    if not m:
        # legacy ids like hep-th/9901001 — keep as-is without version
        return re.sub(r"v\d+$", "", raw)
    return m.group(1)


def _text(el: ET.Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return " ".join(el.text.split())


def _parse_entry(entry: ET.Element) -> dict[str, Any]:
    raw_id = _text(entry.find(f"{ATOM}id"))
    paper_id = normalize_arxiv_id(raw_id)
    title = _text(entry.find(f"{ATOM}title"))
    summary = _text(entry.find(f"{ATOM}summary"))
    published = _text(entry.find(f"{ATOM}published"))[:10]
    authors = [
        _text(a.find(f"{ATOM}name"))
        for a in entry.findall(f"{ATOM}author")
        if _text(a.find(f"{ATOM}name"))
    ]
    primary = entry.find(f"{ARXIV}primary_category")
    primary_category = primary.get("term") if primary is not None else ""
    return {
        "id": paper_id,
        "title": title,
        "authors": authors,
        "abstract": summary,
        "abs_url": f"https://arxiv.org/abs/{paper_id}",
        "pdf_url": f"https://arxiv.org/pdf/{paper_id}",
        "primary_category": primary_category or "cs.LG",
        "published": published,
    }


def _get(url: str, *, attempts: int = 3) -> bytes:
    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=60) as resp:
                return resp.read()
        except Exception as exc:
            last_err = exc
            if attempt < attempts:
                time.sleep(2 * attempt)
    assert last_err is not None
    raise last_err


def search_arxiv(query: str, *, start: int = 0, max_results: int = 100) -> list[dict[str, Any]]:
    params = urlencode(
        {
            "search_query": query,
            "start": start,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    body = _get(f"{API}?{params}")
    root = ET.fromstring(body)
    return [_parse_entry(e) for e in root.findall(f"{ATOM}entry")]


def fetch_by_ids(ids: list[str]) -> list[dict[str, Any]]:
    if not ids:
        return []
    # arXiv id_list accepts comma-separated ids
    chunk_size = 50
    out: list[dict[str, Any]] = []
    for i in range(0, len(ids), chunk_size):
        chunk = ids[i : i + chunk_size]
        params = urlencode({"id_list": ",".join(chunk), "max_results": len(chunk)})
        body = _get(f"{API}?{params}")
        root = ET.fromstring(body)
        out.extend(_parse_entry(e) for e in root.findall(f"{ATOM}entry"))
        if i + chunk_size < len(ids):
            time.sleep(3)
    return out


def fetch_candidates(
    queries: list[str],
    seeds: list[str],
    *,
    page_size: int = 100,
    sleep_s: float = 3.0,
) -> dict[str, dict[str, Any]]:
    """Return map of versionless arXiv id → paper metadata."""
    by_id: dict[str, dict[str, Any]] = {}

    for q in queries:
        papers = search_arxiv(q, max_results=page_size)
        for p in papers:
            by_id[p["id"]] = p
        time.sleep(sleep_s)

    missing_seeds = [normalize_arxiv_id(s) for s in seeds if normalize_arxiv_id(s) not in by_id]
    if missing_seeds:
        for p in fetch_by_ids(missing_seeds):
            by_id[p["id"]] = p

    return by_id
