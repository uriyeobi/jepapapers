"""Optional, network-dependent: capture every arXiv record matching the JEPA query.

Writes pilot/catalogue/arxiv.json. The build and tests only read that snapshot.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from evidence import ROOT

QUERY = ('(ti:JEPA OR abs:JEPA OR ti:"joint embedding predictive" '
         'OR abs:"joint embedding predictive")')
OUT = ROOT / "catalogue" / "arxiv.json"
NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom",
      "o": "http://a9.com/-/spec/opensearch/1.1/"}


def fetch(start, size=100, order="ascending", waits=(20, 45, 90, 180, None), timeout=90):
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(dict(
        search_query=QUERY, start=start, max_results=size,
        sortBy="submittedDate", sortOrder=order))
    request = urllib.request.Request(url, headers={"User-Agent": "jepaandbeyond/1.0"})
    for wait in waits:
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return ET.fromstring(response.read())
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as error:
            print("retry:", error, flush=True)
            if wait is None:
                raise
            time.sleep(wait)


def text(entry, tag):
    return " ".join((entry.findtext(tag, "", NS) or "").split())


def record(entry):
    pid, version = re.search(r"abs/(.+?)v(\d+)$", text(entry, "a:id")).groups()
    return {
        "id": pid, "version": int(version),
        "submitted": text(entry, "a:published")[:10], "updated": text(entry, "a:updated")[:10],
        "title": text(entry, "a:title"),
        "authors": [text(a, "a:name") for a in entry.findall("a:author", NS)],
        "abstract": text(entry, "a:summary"),
        "category": entry.find("x:primary_category", NS).get("term"),
        "comment": text(entry, "x:comment"), "journal": text(entry, "x:journal_ref"),
        "doi": text(entry, "x:doi"),
    }


def main():
    records, total = {}, None
    while total is None or len(records) < total:
        before = len(records)
        page = fetch(before)
        total = int(page.findtext("o:totalResults", namespaces=NS))
        for entry in page.findall("a:entry", NS):
            row = record(entry)
            records[row["id"]] = row
        print(len(records), "of", total, flush=True)
        if len(records) == before:
            raise SystemExit("Incomplete capture; nothing written")
        time.sleep(5)
    OUT.parent.mkdir(exist_ok=True)
    rows = sorted(records.values(), key=lambda r: (r["submitted"], r["id"]))
    OUT.write_text(json.dumps({
        "query": QUERY, "captured": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": total, "records": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
