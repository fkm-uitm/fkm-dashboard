"""
Merge WoS author/quartile/citation data into expert_pubs_enriched.json.

Reads:
  docs/data/expert_pubs_enriched.json  — base (Scopus citations + CiteScore quartile)
  data/wos_author_roles.json           — WoS: jcr_quartile, jcr_category, times_cited

Writes:
  docs/data/expert_pubs_enriched.json  — updated in-place

New fields added to WoS pubs:
  wos_quartile   — JCR quartile (Q1–Q4), from page scraping
  wos_category   — JCR subject category
  wos_cited      — Times Cited (WoS Core Collection)

Run:
  python scripts/merge_enriched.py
"""
import json, re, sys
from pathlib import Path

ROOT        = Path(__file__).parent.parent
PUBS_FILE   = ROOT / "docs" / "data" / "expert_pubs_enriched.json"
WOS_FILE    = ROOT / "data" / "wos_author_roles.json"

def extract_wos_uid(url: str) -> str | None:
    m = re.search(r"(WOS:[A-Z0-9]+)", (url or "").replace("\n", ""))
    return m.group(1) if m else None

def main():
    pubs     = json.loads(PUBS_FILE.read_text(encoding="utf-8"))
    wos_data = json.loads(WOS_FILE.read_text(encoding="utf-8"))

    merged = updated = 0
    for p in pubs:
        if p.get("index_name") != "WEB OF SCIENCE":
            continue
        uid = extract_wos_uid(p.get("url", ""))
        if not uid:
            continue
        entry = wos_data.get(uid)
        if not entry or entry.get("error"):
            continue

        changed = False
        for src_key, dst_key in [
            ("jcr_quartile", "wos_quartile"),
            ("jcr_category", "wos_category"),
            ("times_cited",  "wos_cited"),
        ]:
            val = entry.get(src_key)
            if val is not None and p.get(dst_key) != val:
                p[dst_key] = val
                changed = True

        if changed:
            updated += 1
        merged += 1

    PUBS_FILE.write_text(
        json.dumps(pubs, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8"
    )

    wos_total  = sum(1 for p in pubs if p.get("index_name") == "WEB OF SCIENCE")
    with_q     = sum(1 for p in pubs if p.get("wos_quartile"))
    with_cit   = sum(1 for p in pubs if p.get("wos_cited") is not None)
    sc_cit     = sum(1 for p in pubs if p.get("citedby_count") is not None)
    sc_q       = sum(1 for p in pubs if p.get("quartile"))
    total_cit  = sum((p.get("citedby_count") or 0) for p in pubs) + \
                 sum((p.get("wos_cited") or 0) for p in pubs
                     if p.get("index_name") == "WEB OF SCIENCE"
                     and not any(q.get("index_name") == "SCOPUS" for q in pubs
                                 if q.get("title") == p.get("title")))

    print(f"WoS pubs total         : {wos_total}")
    print(f"WoS merged / updated   : {merged} / {updated}")
    print(f"WoS with JCR quartile  : {with_q} ({with_q*100//wos_total if wos_total else 0}%)")
    print(f"WoS with times cited   : {with_cit} ({with_cit*100//wos_total if wos_total else 0}%)")
    print(f"Scopus with citations  : {sc_cit}")
    print(f"Scopus with CiteScore Q: {sc_q}")
    print(f"Saved -> {PUBS_FILE}")

if __name__ == "__main__":
    main()
