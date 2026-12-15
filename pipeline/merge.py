from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any


def load_site_papers(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_overrides(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_site_papers(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def paper_from_candidate(
    candidate: dict[str, Any],
    judgment: dict[str, Any],
    *,
    venue: str = "",
) -> dict[str, Any]:
    return {
        "id": candidate["id"],
        "title": candidate["title"],
        "authors": candidate.get("authors") or [],
        "abstract": candidate.get("abstract") or "",
        "abs_url": candidate.get("abs_url") or f"https://arxiv.org/abs/{candidate['id']}",
        "pdf_url": candidate.get("pdf_url") or f"https://arxiv.org/pdf/{candidate['id']}",
        "primary_category": candidate.get("primary_category") or "cs.LG",
        "published": candidate.get("published") or "",
        "venue": venue or "",
        "tags": judgment.get("tags") or ["foundations"],
        "jepa_note": judgment.get("jepa_note") or "",
        "repo": judgment.get("repo") or "",
    }


def apply_override(paper: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(paper)
    for key in ("title", "jepa_note", "venue", "repo", "primary_category", "published"):
        if key in override and override[key] is not None:
            out[key] = override[key]
    if "tags" in override and override["tags"] is not None:
        out["tags"] = list(override["tags"])
    if "authors" in override and override["authors"] is not None:
        out["authors"] = list(override["authors"])
    return out


def merge_accept(
    payload: dict[str, Any],
    paper: dict[str, Any],
    overrides: dict[str, Any],
) -> dict[str, Any]:
    paper_id = paper["id"]
    ov = overrides.get(paper_id) or {}
    if ov.get("exclude"):
        # Ensure excluded papers are not present
        payload["papers"] = [p for p in payload["papers"] if p["id"] != paper_id]
        return payload

    merged = apply_override(paper, ov)
    papers = payload.get("papers") or []
    by_id = {p["id"]: p for p in papers}
    existing = by_id.get(paper_id)
    if existing:
        # Preserve venue/repo/note if override/judgment left them empty
        for key in ("venue", "repo", "jepa_note", "tags"):
            if not merged.get(key) and existing.get(key):
                merged[key] = existing[key]
        by_id[paper_id] = {**existing, **merged, "id": paper_id}
    else:
        by_id[paper_id] = merged

    # Force-include overrides for ids not in catalogue yet are handled by run.py
    payload["papers"] = sorted(by_id.values(), key=lambda p: p.get("published") or "", reverse=True)
    payload["generated"] = date.today().isoformat()
    return payload


def apply_all_overrides(payload: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    papers = []
    by_id = {p["id"]: p for p in payload.get("papers") or []}
    for paper_id, ov in overrides.items():
        if ov.get("exclude") and paper_id in by_id:
            del by_id[paper_id]
            continue
        if paper_id in by_id:
            by_id[paper_id] = apply_override(by_id[paper_id], ov)
    papers = sorted(by_id.values(), key=lambda p: p.get("published") or "", reverse=True)
    payload["papers"] = papers
    return payload
