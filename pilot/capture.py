"""Optional, paced source capture. Never invoked by the offline build."""
import json
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
IDS = """2301.08243 2307.12698 2311.15830 2403.00504 2404.08471 2506.09985
2511.08544 2512.10942 2612.24874 2612.24306 2612.24257 2612.24160
2612.24096 2612.13120 2612.16795 2612.23371""".split()


def clean(text):
    return " ".join(text.split())


def capture(pid):
    request = Request(f"https://arxiv.org/abs/{pid}", headers={"User-Agent": "PapersOnJEPA/0.1 (local research pilot)"})
    with urlopen(request, timeout=25) as response:
        page = BeautifulSoup(response.read(), "html.parser")
    history = clean(page.select_one(".submission-history").get_text(" ", strip=True))
    revisions = re.findall(r"\[v(\d+)\]\s*([A-Z][a-z]+, \d+ [A-Za-z]+ \d+ \d+:\d+:\d+ \w+)", history)
    if not revisions or revisions[0][0] != "1":
        raise ValueError(history[:220])
    meta = lambda name: [clean(x["content"]) for x in page.select(f'meta[name="citation_{name}"]')]
    if meta("arxiv_id")[0].split("v")[0] != pid:
        raise ValueError("source ID mismatch")
    return {
        "id": pid, "version": int(revisions[-1][0]),
        "submitted": parsedate_to_datetime(revisions[0][1]).date().isoformat(),
        "title": meta("title")[0], "authors": meta("author"),
        "abstract": clean(page.select_one("blockquote.abstract").get_text(" ", strip=True)).removeprefix("Abstract:").strip(),
        "retrieved": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


if __name__ == "__main__":
    folder = HERE / "sources"
    folder.mkdir(exist_ok=True)
    for pid in IDS:
        path = folder / f"{pid}.json"
        if path.exists():
            continue
        try:
            row = capture(pid)
            print(pid, row["version"], row["submitted"], row["title"], flush=True)
            path.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n")
        except Exception as exc:
            print(pid, exc, flush=True)
            if getattr(exc, "code", None) == 429 or isinstance(exc, (ValueError, AttributeError)):
                break
        time.sleep(3.2)
