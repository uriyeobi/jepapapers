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

# Cheap, widely available default. Override with OPENAI_MODEL.
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_BASE_URL = "https://api.openai.com/v1"

_ipv4_patched = False
_client = None
_client_key: tuple[str, str, str] | None = None


class FatalGateError(RuntimeError):
    """Non-retryable gate failure (billing, auth, bad model, bad config)."""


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


def resolve_model() -> str:
    return os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_MODEL


def resolve_base_url() -> str:
    # Empty OPENAI_BASE_URL (common in Actions when the repo var is unset)
    # must not reach the SDK — it builds protocol-less URLs.
    raw = os.environ.get("OPENAI_BASE_URL", "").strip()
    if not raw:
        os.environ.pop("OPENAI_BASE_URL", None)
        return DEFAULT_BASE_URL
    if not raw.startswith(("http://", "https://")):
        raise FatalGateError(
            f"OPENAI_BASE_URL must start with http:// or https:// (got {raw!r})"
        )
    return raw


def _get_client():
    global _client, _client_key
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise FatalGateError(
            "OPENAI_API_KEY is missing. Add it as a GitHub Actions secret "
            "(Settings → Secrets and variables → Actions)."
        )

    base_url = resolve_base_url()
    model = resolve_model()
    key = (api_key, base_url, model)
    if _client is not None and _client_key == key:
        return _client, model

    _prefer_ipv4()
    from openai import OpenAI

    _client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        max_retries=2,
        timeout=60.0,
    )
    _client_key = key
    return _client, model


def _classify_openai_error(exc: BaseException) -> Exception:
    """Map SDK errors to FatalGateError when retrying cannot help."""
    try:
        from openai import (
            APIConnectionError,
            AuthenticationError,
            BadRequestError,
            NotFoundError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:  # pragma: no cover
        return RuntimeError(_format_exc(exc))

    msg = _format_exc(exc)
    lower = msg.lower()

    if isinstance(exc, AuthenticationError):
        return FatalGateError(
            "OpenAI rejected the API key (401). Recreate the key and update "
            f"the OPENAI_API_KEY secret. Details: {msg}"
        )
    if isinstance(exc, PermissionDeniedError):
        return FatalGateError(
            "OpenAI permission denied (403). If the key is Restricted, allow "
            f"model requests. Details: {msg}"
        )
    if isinstance(exc, NotFoundError) or "model_not_found" in lower:
        return FatalGateError(
            f"OpenAI model not found. Set repo variable OPENAI_MODEL to a model "
            f"your project can use (default {DEFAULT_MODEL}). Details: {msg}"
        )
    if isinstance(exc, BadRequestError) and "response_format" in lower:
        return FatalGateError(
            "Model rejected JSON response_format. Pick a chat model that "
            f"supports JSON mode via OPENAI_MODEL. Details: {msg}"
        )
    if isinstance(exc, RateLimitError) or "429" in msg:
        if any(
            s in lower
            for s in (
                "insufficient_quota",
                "no credits remaining",
                "billing",
                "quota",
                "exceeded your current quota",
            )
        ):
            return FatalGateError(
                "OpenAI account has no API credits. Add prepaid credit at "
                "https://platform.openai.com/settings/organization/billing/ "
                f"then re-run. Details: {msg}"
            )
        # Transient rate limit — caller may retry.
        return RuntimeError(f"OpenAI rate limit (retryable): {msg}")
    if isinstance(exc, APIConnectionError):
        return RuntimeError(f"OpenAI connection error (retryable): {msg}")
    return RuntimeError(msg)


def preflight() -> str:
    """One cheap chat call before the batch. Returns model name on success."""
    client, model = _get_client()
    try:
        client.chat.completions.create(
            model=model,
            temperature=0,
            max_tokens=1,
            messages=[{"role": "user", "content": "ping"}],
        )
    except Exception as exc:
        raise _classify_openai_error(exc) from exc
    return model


def judge_paper(paper: dict[str, Any], prompt: str) -> tuple[dict[str, Any], str]:
    """Return (normalized judgment, model_name). Requires OPENAI_API_KEY."""
    client, model = _get_client()

    user = {
        "id": paper["id"],
        "title": paper["title"],
        "primary_category": paper.get("primary_category", ""),
        "abstract": paper.get("abstract", ""),
    }

    last_err: Exception | None = None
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
        except json.JSONDecodeError as exc:
            last_err = RuntimeError(f"Model returned non-JSON: {exc}")
            if attempt < 3:
                time.sleep(attempt)
                continue
            raise last_err from exc
        except Exception as exc:
            mapped = _classify_openai_error(exc)
            if isinstance(mapped, FatalGateError):
                raise mapped from exc
            last_err = mapped
            if attempt < 3:
                time.sleep(2 * attempt)
                continue
            raise mapped from exc

    raise last_err or RuntimeError("unknown gate failure")
