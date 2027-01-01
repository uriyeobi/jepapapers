---
name: screen-jepa
description: Screen a candidate paper against the JEPA-only inclusion rubric and produce a structured include, exclude, or hold decision.
disable-model-invocation: true
---

# Screen JEPA Candidate

1. Read `research/research-scope.md`.
2. Inspect the candidate's title, abstract, and source version.
3. Classify as:
   - `include` with a role (`Core`, `Extension`, or `Investigation`) and literal abstract excerpts as evidence.
   - `exclude` with a concrete reason when JEPA is absent or incidental.
   - `hold` when evidence is incomplete, mixed, or disputed.
4. Record the draft in `pilot/screening.json`, then run `python3 -B pilot/evidence.py` to validate it and print its revision identifier.
