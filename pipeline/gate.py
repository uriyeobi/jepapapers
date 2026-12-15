from __future__ import annotations

import json
import os
import re
import socket
import time
from pathlib import Path
from typing import Any

ALLOWED_TAGS = frozenset(
    {
        "foundations",
        "video",
        "image",
        "robotics",
        "planning",
        "theory",
        "evaluation",
        "multimodal",
        "3d-spatial",
        "survey",
    }
)

REPO_RE = re.compile(r"https?://(?:github|gitlab)\.com/[^\s)>\]]+", re.I)

_ipv4_patched = False


def load_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _prefer_ipv4() -> None:
    """Prefer A records; some CI runners fail OpenAI over IPv6."""
    global _ipv4_patched
    if _ipv4_patched:
        return
    orig = socket.getaddrinfo

    def getaddrinfo_ipv4(host, port, family=0, type=0, proto=0, flags=0):  # noqa: A002
        infos = orig(host, port, family, type, proto, flags)
        v4 = [i for i in infos if i[0] == socket.AF_INET]
        return v4 or infos

    socket.getaddrinfo = getaddrinfo_ipv4  # type: ignore[assignment]
    _ipv4_patched = True


def _fallback_repo(abstract: str) -> str:
    m = REPO_RE.search(abstract or "")
    return m.group(0).rstrip(".,;") if m else ""


def _normalize_result(raw: dict[str, Any], abstract: str) -> dict[str, Any]:
    relevant = bool(raw.get("relevant"))
    tags = [t for t in (raw.get("tags") or []) if t in ALLOWED_TAGS]
    repo = (raw.get("repo") or "").strip() or _fallback_repo(abstract)
    if not relevant:
        return {
            "relevant": False,
            "reason": (raw.get("reason") or "not JEPA-central").strip(),
            "jepa_note": "",
            "tags": [],
            "repo": "",
        }
    return {
        "relevant": True,
        "reason": (raw.get("reason") or "JEPA-related").strip(),
        "jepa_note": (raw.get("jepa_note") or "").strip(),
        "tags": tags or ["foundations"],
        "repo": repo,
    }


def _format_exc(exc: BaseException) -> str:
    parts = [str(exc)]
    cur: BaseException | None = exc
    seen: set[int] = set()
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        cause = cur.__cause__ or cur.__context__
        if cause is None or cause is cur:
            break
        parts.append(f"caused by: {cause!r}")
        cur = cause
    return " | ".join(parts)


def judge_paper(paper: dict[str, Any], prompt: str) -> tuple[dict[str, Any], str]:
    """Return (normalized judgment, model_name). Requires OPENAI_API_KEY."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for the JEPA relevance gate")

    model = os.environ.get("OPENAI_MODEL", "").strip() or "gpt-4.1-mini"
    # GitHub Actions often exports OPENAI_BASE_URL="" when the repo var is unset.
    # An empty value makes the OpenAI SDK build URLs without https://.
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
    if not os.environ.get("OPENAI_BASE_URL", "").strip():
        os.environ.pop("OPENAI_BASE_URL", None)

    _prefer_ipv4()

    from openai import APIConnectionError, OpenAI

    client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        max_retries=5,
        timeout=60.0,
    )

    user = {
        "id": paper["id"],
        "title": paper["title"],
        "primary_category": paper.get("primary_category", ""),
        "abstract": paper.get("abstract", ""),
    }

    last_err: BaseException | None = None
    for attempt in range(1, 4):
        try:
            completion = client.chat.completions.create(
                model=model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": prompt},
                    {
                        "role": "user",
                        "content": "Classify this paper.\n\n"
                        + json.dumps(user, ensure_ascii=False),
                    },
                ],
            )
            content = completion.choices[0].message.content or "{}"
            raw = json.loads(content)
            return _normalize_result(raw, paper.get("abstract", "")), model
        except APIConnectionError as exc:
            last_err = exc
            if attempt < 3:
                time.sleep(2 * attempt)
                continue
            raise RuntimeError(_format_exc(exc)) from exc
        except Exception as exc:
            raise RuntimeError(_format_exc(exc)) from exc

    raise RuntimeError(_format_exc(last_err or RuntimeError("unknown gate failure")))
