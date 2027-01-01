"""Read three catalogues; write only the pilot's reconciliation report."""
import json
import subprocess
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
LIVE = "https://uriyeobi.github.io/jepapapers/site_papers.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=HERE.parent, text=True).strip()


def compare(a, b):
    return {
        "only_left": sorted(a.keys() - b.keys()),
        "only_right": sorted(b.keys() - a.keys()),
        "shared": len(a.keys() & b.keys()),
        "changed_fields": {
            pid: sorted(k for k in a[pid].keys() | b[pid].keys()
                        if k not in a[pid] or k not in b[pid] or a[pid][k] != b[pid][k])
            for pid in sorted(a.keys() & b.keys()) if a[pid] != b[pid]
        },
    }


def main():
    ref = git("rev-parse", "origin/main")
    path = "data/site_papers.json"
    with urlopen(LIVE, timeout=30) as response:
        live = json.load(response)
    inputs = {
        "local": json.loads((HERE.parent / path).read_text()),
        "upstream": json.loads(git("show", f"{ref}:{path}")),
        "deployed": live,
    }
    report = {"head": git("rev-parse", "HEAD"), "upstream": ref, "url": LIVE}
    index = {}
    for name, payload in inputs.items():
        rows = payload["papers"]
        index[name] = {p["id"]: p for p in rows}
        if len(index[name]) != len(rows):
            raise ValueError(f"duplicate IDs in {name}")
        stats = {
            "generated": payload["generated"], "works": len(rows),
            "versioned": sum(bool(p.get("version") or p.get("source_version")) for p in rows),
            "expanded": sorted(p["id"] for p in rows if p.get("eli5")),
        }
        report[name + "_summary"] = stats
        print(name, stats)
    for left, right in [("local", "upstream"), ("upstream", "deployed"), ("local", "deployed")]:
        diff = compare(index[left], index[right])
        report[f"{left}_vs_{right}"] = diff
        print(left, right, "unique on each side:", len(diff["only_left"]), len(diff["only_right"]),
              "shared:", diff["shared"], "changed:", len(diff["changed_fields"]),
              Counter(k for fields in diff["changed_fields"].values() for k in fields))
    report["version_policy"] = "Missing arXiv version is unknown, not evidence of identical revisions."
    (HERE / "inventory.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
