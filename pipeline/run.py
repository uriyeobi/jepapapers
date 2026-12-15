from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from . import arxiv_fetch, decisions, gate, merge, paths, venue


def load_config() -> dict[str, Any]:
    cfg = yaml.safe_load(paths.QUERIES.read_text(encoding="utf-8")) or {}
    return {
        "queries": list(cfg.get("queries") or []),
        "seeds": [arxiv_fetch.normalize_arxiv_id(s) for s in (cfg.get("seeds") or [])],
        "max_new_judgments": int(cfg.get("max_new_judgments") or 40),
        "arxiv_page_size": int(cfg.get("arxiv_page_size") or 100),
    }


def _write_summary(
    *,
    accepted: int,
    skipped: int,
    changed: bool,
    total_papers: int,
    pending: int,
    error: str | None = None,
) -> None:
    summary = {
        "accepted": accepted,
        "skipped": skipped,
        "changed": changed,
        "total_papers": total_papers,
        "pending": pending,
    }
    if error:
        summary["error"] = error
    Path("ingest_summary.json").write_text(json.dumps(summary) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)


def _persist(
    payload: dict[str, Any],
    *,
    accepted: int,
    skipped: int,
    changed: bool,
    pending: int,
    error: str | None = None,
) -> None:
    if changed:
        payload["generated"] = date.today().isoformat()
        merge.save_site_papers(paths.SITE_PAPERS, payload)
        print(
            f"Wrote {paths.SITE_PAPERS.relative_to(paths.ROOT)} "
            f"(accept={accepted}, skip={skipped}, total={len(payload['papers'])})",
            flush=True,
        )
    _write_summary(
        accepted=accepted,
        skipped=skipped,
        changed=changed,
        total_papers=len(payload.get("papers") or []),
        pending=pending,
        error=error,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JEPA paper ingest")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and list new candidates without calling the LLM or writing data",
    )
    parser.add_argument(
        "--skip-venue",
        action="store_true",
        help="Do not look up conference/journal venues",
    )
    parser.add_argument(
        "--max-new",
        type=int,
        default=None,
        help="Override max new LLM judgments for this run",
    )
    parser.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip the cheap OpenAI chat probe before judging",
    )
    args = parser.parse_args(argv)

    cfg = load_config()
    max_new = args.max_new if args.max_new is not None else cfg["max_new_judgments"]

    print("Fetching arXiv candidates…", flush=True)
    try:
        candidates = arxiv_fetch.fetch_candidates(
            cfg["queries"],
            cfg["seeds"],
            page_size=cfg["arxiv_page_size"],
        )
    except Exception as exc:
        print(f"arXiv fetch failed: {exc}", file=sys.stderr, flush=True)
        _write_summary(
            accepted=0,
            skipped=0,
            changed=False,
            total_papers=0,
            pending=0,
            error=f"arxiv: {exc}",
        )
        return 1
    print(f"Candidates: {len(candidates)}", flush=True)

    ledger = decisions.load_decisions(paths.DECISIONS)
    overrides = merge.load_overrides(paths.OVERRIDES)
    payload = merge.load_site_papers(paths.SITE_PAPERS)

    # Force-exclude from overrides: record skip if unseen
    for oid, ov in overrides.items():
        if ov.get("exclude") and oid not in ledger:
            decisions.append_decision(
                paths.DECISIONS,
                paper_id=oid,
                status="skip",
                reason="override exclude",
                model="override",
            )
            ledger[oid] = {"id": oid, "status": "skip"}

    new_ids = [
        pid
        for pid in sorted(
            (p for p in candidates if p not in ledger),
            key=lambda p: candidates[p].get("published") or "",
            reverse=True,
        )
    ]
    # Force-include overrides that are not yet accepted
    for oid, ov in overrides.items():
        if ov.get("include") and oid not in ledger and oid in candidates:
            if oid not in new_ids:
                new_ids.insert(0, oid)

    print(f"Unseen ids: {len(new_ids)} (cap {max_new})", flush=True)

    if args.dry_run:
        for pid in new_ids[:max_new]:
            title = candidates[pid]["title"]
            print(f"  would judge {pid}: {title[:80]}")
        if len(new_ids) > max_new:
            print(f"  …and {len(new_ids) - max_new} more next run")
        return 0

    if not args.skip_preflight and any(
        not (overrides.get(pid) or {}).get("include")
        and not (overrides.get(pid) or {}).get("exclude")
        for pid in new_ids[:max_new]
    ):
        print("OpenAI preflight…", flush=True)
        try:
            model = gate.preflight()
            print(f"  OK ({model})", flush=True)
        except gate.FatalGateError as exc:
            print(f"preflight failed: {exc}", file=sys.stderr, flush=True)
            _write_summary(
                accepted=0,
                skipped=0,
                changed=False,
                total_papers=len(payload.get("papers") or []),
                pending=len(new_ids),
                error=str(exc),
            )
            return 1
        except Exception as exc:
            print(f"preflight failed: {exc}", file=sys.stderr, flush=True)
            _write_summary(
                accepted=0,
                skipped=0,
                changed=False,
                total_papers=len(payload.get("papers") or []),
                pending=len(new_ids),
                error=str(exc),
            )
            return 1

    prompt = gate.load_prompt(paths.GATE_PROMPT)
    accepted = 0
    skipped = 0
    changed = False
    pending = max(0, len(new_ids) - min(len(new_ids), max_new))

    to_judge = new_ids[:max_new]
    for i, pid in enumerate(to_judge):
        paper = candidates[pid]
        ov = overrides.get(pid) or {}

        if ov.get("exclude"):
            decisions.append_decision(
                paths.DECISIONS,
                paper_id=pid,
                status="skip",
                reason="override exclude",
                model="override",
            )
            skipped += 1
            changed = True
            continue

        if ov.get("include"):
            judgment = {
                "relevant": True,
                "reason": "override include",
                "jepa_note": ov.get("jepa_note") or "Manually included JEPA paper.",
                "tags": ov.get("tags") or ["foundations"],
                "repo": ov.get("repo") or "",
            }
            model_name = "override"
        else:
            print(f"[{i + 1}/{len(to_judge)}] Judging {pid}…", flush=True)
            try:
                judgment, model_name = gate.judge_paper(paper, prompt)
            except Exception as exc:
                print(f"  gate error for {pid}: {exc}", file=sys.stderr, flush=True)
                # Persist accepts already decided so they are not stranded
                # (decisions.jsonl already written; site_papers must match).
                _persist(
                    payload,
                    accepted=accepted,
                    skipped=skipped,
                    changed=changed,
                    pending=pending + (len(to_judge) - i),
                    error=str(exc),
                )
                return 1

        status = "accept" if judgment["relevant"] else "skip"
        decisions.append_decision(
            paths.DECISIONS,
            paper_id=pid,
            status=status,
            reason=judgment.get("reason") or status,
            model=model_name,
        )
        ledger[pid] = {"id": pid, "status": status}
        changed = True

        if status == "accept":
            v = (ov.get("venue") if ov.get("venue") is not None else None)
            if v is None and not args.skip_venue:
                v = venue.lookup_venue(pid)
                time.sleep(0.2)
            v = v or ""
            row = merge.paper_from_candidate(paper, judgment, venue=v)
            payload = merge.merge_accept(payload, row, overrides)
            accepted += 1
            print(f"  accept: {paper['title'][:72]}", flush=True)
        else:
            skipped += 1
            print(f"  skip: {judgment.get('reason', '')[:72]}", flush=True)

    # Re-apply overrides on full catalogue; drop excludes
    before = json.dumps(payload.get("papers"), sort_keys=True)
    payload = merge.apply_all_overrides(payload, overrides)
    after = json.dumps(payload.get("papers"), sort_keys=True)
    if before != after:
        changed = True

    _persist(
        payload,
        accepted=accepted,
        skipped=skipped,
        changed=changed,
        pending=pending,
    )
    if not changed:
        print("No data changes.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
