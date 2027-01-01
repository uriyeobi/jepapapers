"""Optional, network-dependent: snapshot Crossref publisher records for catalogue DOIs."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from evidence import ROOT, read


def main():
    out = {}
    for row in read(ROOT / "catalogue" / "arxiv.json")["records"]:
        if not row["doi"]:
            continue
        doi = row["doi"].split()[0]
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "jepapapers-pilot/0.1"})
            with urllib.request.urlopen(request, timeout=40) as response:
                work = json.load(response)["message"]
        except urllib.error.HTTPError as error:
            print(row["id"], doi, error.code, flush=True)
            continue  # Zenodo and other repositories are not Crossref publisher records.
        out[row["id"]] = {
            "doi": doi, "type": work.get("type"), "title": (work.get("title") or [""])[0],
            "container": (work.get("container-title") or [""])[0],
            "event": (work.get("event") or {}).get("name", ""),
            "year": (work.get("published") or work.get("issued") or {}).get("date-parts", [[None]])[0][0],
        }
        time.sleep(0.3)
    path = ROOT / "catalogue" / "crossref.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for pid, work in out.items():
        print(pid, "|", work["type"], "|", work["container"][:90], "|", work["event"][:60], "|", work["year"])


if __name__ == "__main__":
    main()
