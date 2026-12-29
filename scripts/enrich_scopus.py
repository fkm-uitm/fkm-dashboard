"""
enrich_scopus.py — Enrich FKM publications with citation counts and Q1/Q2 quartile.

Uses the Scopus API (Abstract Retrieval + Serial Title) to fetch:
  - citedby_count  : total citations for each Scopus paper
  - issn           : journal ISSN (needed for quartile lookup)
  - quartile       : Q1/Q2/Q3/Q4 based on CiteScore percentile in publication year
  - citescore      : journal CiteScore for the publication year

Output:
  docs/data/expert_pubs_enriched.json  — full pub list, Scopus papers enriched
  data/journal_quartile_cache.json     — ISSN → year → quartile cache (reused across runs)

Usage:
  python scripts/enrich_scopus.py            # enrich all, resume from checkpoint
  python scripts/enrich_scopus.py --limit 50 # test on first 50 Scopus pubs
"""

import json, re, time, argparse, sys, io
from pathlib import Path

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

# ── Config ────────────────────────────────────────────────────────────────────
import os
API_KEY   = os.environ.get("SCOPUS_API_KEY", "")
if not API_KEY:
    raise SystemExit("ERROR: SCOPUS_API_KEY environment variable not set. "
                     "Set it before running: set SCOPUS_API_KEY=<your_key>")
ROOT      = Path(__file__).parent.parent
# Read from enriched file (which transform_expert.py now keeps in sync)
# Fall back to plain pubs file if enriched doesn't exist yet
_enriched = ROOT / "docs" / "data" / "expert_pubs_enriched.json"
_plain    = ROOT / "docs" / "data" / "expert_pubs.json"
PUBS_FILE = _enriched if _enriched.exists() else _plain
OUT_FILE  = ROOT / "docs" / "data" / "expert_pubs_enriched.json"
ABS_CACHE = ROOT / "data" / "scopus_abstract_cache.json"   # eid → {citedby, issn}
JNL_CACHE = ROOT / "data" / "journal_quartile_cache.json"  # issn → year → quartile

DELAY     = 0.35   # seconds between API calls
MAX_RETRY = 3

HEADERS = {
    "X-ELS-APIKey": API_KEY,
    "Accept": "application/json",
}


# ── Helpers ───────────────────────────────────────────────────────────────────
def _get(url: str) -> dict | None:
    """HTTP GET with retry and rate-limit handling."""
    for attempt in range(MAX_RETRY):
        try:
            req = Request(url, headers=HEADERS)
            with urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except HTTPError as e:
            if e.code == 429:
                print(f"  Rate limited — waiting 10s…")
                time.sleep(10)
            elif e.code in (401, 403):
                print(f"  Auth error {e.code} — check API key / institutional access")
                return None
            elif e.code == 404:
                return None
            else:
                print(f"  HTTP {e.code} for {url[:80]}")
                time.sleep(2)
        except URLError as e:
            print(f"  URL error: {e.reason}")
            time.sleep(2)
        except Exception as e:
            print(f"  Error: {e}")
            time.sleep(2)
    return None


def extract_eid(url: str) -> str | None:
    """Extract Scopus EID from a URL. Returns '2-s2.0-XXXXXXXXX' or None."""
    if not url:
        return None
    # Pattern 1: eid=2-s2.0-XXXXXXXX
    m = re.search(r"eid=(2-s2\.0-\d+)", url)
    if m:
        return m.group(1)
    # Pattern 2: /pages/publications/XXXXXXXX  (numeric ID without prefix)
    m = re.search(r"/pages/publications/(\d+)", url)
    if m:
        return f"2-s2.0-{m.group(1)}"
    # Pattern 3: bare 2-s2.0- anywhere
    m = re.search(r"(2-s2\.0-\d+)", url)
    if m:
        return m.group(1)
    return None


def percentile_to_quartile(pct: float) -> str:
    """Convert CiteScore percentile to Q1/Q2/Q3/Q4."""
    if pct >= 75:
        return "Q1"
    elif pct >= 50:
        return "Q2"
    elif pct >= 25:
        return "Q3"
    return "Q4"


# ── Step 1: Abstract API — fetch citedby + ISSN per EID ──────────────────────
def fetch_abstract(eid: str) -> dict | None:
    """
    Fetch citedby-count and ISSN for a single EID.
    Returns {"citedby": int, "issn": str | None} or None on error.
    """
    url = (
        f"https://api.elsevier.com/content/abstract/scopus_id/{eid.replace('2-s2.0-', '')}"
        f"?field=citedby-count,prism:issn,prism:eIssn,prism:coverDate&apiKey={API_KEY}"
    )
    data = _get(url)
    if not data:
        return None
    try:
        ab = data["abstracts-retrieval-response"]
        core = ab.get("coredata", {})
        cited = core.get("citedby-count")
        # API may return "XXXX-XXXX YYYY-YYYY" (print + eISSN) — take first token only
        raw_issn = (core.get("prism:issn") or core.get("prism:eIssn") or "").strip()
        issn = raw_issn.split()[0].replace("-", "") if raw_issn else None
        cover = core.get("prism:coverDate", "")
        year  = cover[:4] if cover else None
        return {
            "citedby": int(cited) if cited is not None else None,
            "issn":    issn,
            "year":    year,
        }
    except Exception as e:
        return None


# ── Step 2: Serial Title API — fetch quartile for ISSN + year ────────────────
def fetch_quartile(issn: str, year: str, jnl_cache: dict) -> str | None:
    """
    Lookup quartile for a journal ISSN in a given year.
    Uses jnl_cache[issn][year] to avoid re-fetching.
    Returns 'Q1'/'Q2'/'Q3'/'Q4' or None.
    """
    if not issn or not year:
        return None

    # Normalise ISSN to XXXX-XXXX format
    issn_fmt = f"{issn[:4]}-{issn[4:]}" if len(issn) == 8 and "-" not in issn else issn

    if issn_fmt in jnl_cache and year in jnl_cache[issn_fmt]:
        return jnl_cache[issn_fmt][year]

    url = (
        f"https://api.elsevier.com/content/serial/title/issn/{issn_fmt}"
        f"?field=citeScoreYearInfoList&apiKey={API_KEY}"
    )
    data = _get(url)
    time.sleep(DELAY)

    if not data:
        jnl_cache.setdefault(issn_fmt, {})[year] = None
        return None

    try:
        entries = data.get("serial-metadata-response", {}).get("entry", [])
        if not entries:
            jnl_cache.setdefault(issn_fmt, {})[year] = None
            return None

        year_infos = entries[0].get("citeScoreYearInfoList", {}).get("citeScoreYearInfo", [])
        # Find the matching year (or closest complete year before it)
        years_available = {}
        for yi in year_infos:
            y = yi.get("@year", "")
            status = yi.get("@status", "")
            if status != "Complete":
                continue
            info_list = yi.get("citeScoreInformationList", [{}])
            ranks = info_list[0].get("citeScoreInfo", [{}])[0].get("citeScoreSubjectRank", [])
            if ranks:
                # Use the highest percentile across subject areas (best quartile)
                best_pct = max(float(r.get("percentile", 0)) for r in ranks)
                years_available[y] = best_pct

        # Find the year or fall back to nearest earlier year
        target = year
        if target not in years_available:
            earlier = [y for y in sorted(years_available.keys()) if y <= target]
            target = earlier[-1] if earlier else None

        if target and target in years_available:
            q = percentile_to_quartile(years_available[target])
            jnl_cache.setdefault(issn_fmt, {})[year] = q
            return q

    except Exception as e:
        pass

    jnl_cache.setdefault(issn_fmt, {})[year] = None
    return None


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="Only process first N Scopus pubs (0 = all)")
    parser.add_argument("--reset", action="store_true", help="Ignore existing cache and start fresh")
    args = parser.parse_args()

    # Load data
    pubs = json.loads(PUBS_FILE.read_text(encoding="utf-8"))
    scopus_pubs = [p for p in pubs if "SCOPUS" in p.get("index_name", "").upper()]

    # Incremental: skip pubs already enriched (have citedby_count) unless --reset
    if not args.reset:
        already_done = sum(1 for p in scopus_pubs if p.get("citedby_count") is not None)
        scopus_pubs_new = [p for p in scopus_pubs if p.get("citedby_count") is None]
        print(f"Total pubs: {len(pubs)}  |  Scopus pubs: {len(scopus_pubs)}  |  Already enriched: {already_done}  |  New to enrich: {len(scopus_pubs_new)}")
        scopus_pubs = scopus_pubs_new
    else:
        print(f"Total pubs: {len(pubs)}  |  Scopus pubs to enrich (--reset): {len(scopus_pubs)}")

    if args.limit:
        scopus_pubs = scopus_pubs[:args.limit]

    # Load caches
    abs_cache: dict = {}
    jnl_cache: dict = {}
    if not args.reset:
        if ABS_CACHE.exists():
            abs_cache = json.loads(ABS_CACHE.read_text(encoding="utf-8"))
            print(f"Abstract cache: {len(abs_cache)} EIDs loaded")
        if JNL_CACHE.exists():
            jnl_cache = json.loads(JNL_CACHE.read_text(encoding="utf-8"))
            print(f"Journal cache: {len(jnl_cache)} ISSNs loaded")

    # ── Phase 1: Fetch citations + ISSN per EID ───────────────────────────────
    print(f"\n── Phase 1: Abstract API (citations + ISSN) ──")
    todo_eids = []
    eid_map = {}  # eid → pub ref list

    for p in scopus_pubs:
        eid = extract_eid(p.get("url", ""))
        if not eid:
            continue
        eid_map.setdefault(eid, []).append(p.get("ref", p.get("title", "")))
        if eid not in abs_cache:
            todo_eids.append(eid)

    todo_eids = list(dict.fromkeys(todo_eids))  # deduplicate, preserve order
    print(f"EIDs to fetch: {len(todo_eids)}  (cached: {len(abs_cache)})")

    for i, eid in enumerate(todo_eids):
        result = fetch_abstract(eid)
        abs_cache[eid] = result or {}
        time.sleep(DELAY)
        if (i + 1) % 25 == 0 or (i + 1) == len(todo_eids):
            pct = (i + 1) * 100 // len(todo_eids)
            cited = result.get("citedby") if result else "err"
            print(f"  [{pct:3d}%] {i+1}/{len(todo_eids)}  {eid}  cited={cited}")
            ABS_CACHE.write_text(json.dumps(abs_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    if todo_eids:
        ABS_CACHE.write_text(json.dumps(abs_cache, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Abstract cache saved → {ABS_CACHE}")

    # ── Phase 2: Fetch quartile per unique ISSN+year ──────────────────────────
    print(f"\n── Phase 2: Serial Title API (quartile) ──")
    issn_year_pairs = set()
    for eid, info in abs_cache.items():
        if info and info.get("issn") and info.get("year"):
            issn_year_pairs.add((info["issn"], info["year"]))

    todo_jnl = [(issn, yr) for issn, yr in issn_year_pairs
                if f"{issn[:4]}-{issn[4:]}" not in jnl_cache
                or yr not in jnl_cache.get(f"{issn[:4]}-{issn[4:]}", {})]

    print(f"ISSN+year pairs: {len(issn_year_pairs)}  |  to fetch: {len(todo_jnl)}")

    for i, (issn, yr) in enumerate(todo_jnl):
        fetch_quartile(issn, yr, jnl_cache)
        if (i + 1) % 20 == 0 or (i + 1) == len(todo_jnl):
            pct = (i + 1) * 100 // len(todo_jnl)
            print(f"  [{pct:3d}%] {i+1}/{len(todo_jnl)}  ISSN={issn}  year={yr}")
            JNL_CACHE.write_text(json.dumps(jnl_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    if todo_jnl:
        JNL_CACHE.write_text(json.dumps(jnl_cache, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Journal cache saved → {JNL_CACHE}")

    # ── Phase 3: Build enriched pub list ─────────────────────────────────────
    print(f"\n── Phase 3: Building enriched output ──")
    enriched = []
    q_counts = {"Q1": 0, "Q2": 0, "Q3": 0, "Q4": 0, "unknown": 0}

    for p in pubs:
        ep = dict(p)  # copy

        if "SCOPUS" in p.get("index_name", "").upper():
            eid = extract_eid(p.get("url", ""))
            info = abs_cache.get(eid, {}) if eid else {}

            cited = info.get("citedby")
            issn  = info.get("issn")
            year  = info.get("year") or (p.get("date", "")[:4] if p.get("date") else None)

            issn_fmt = f"{issn[:4]}-{issn[4:]}" if issn and len(issn) == 8 else issn
            quartile = jnl_cache.get(issn_fmt, {}).get(year) if issn_fmt and year else None

            ep["citedby_count"] = cited
            ep["issn"]          = issn_fmt
            ep["quartile"]      = quartile
            q_counts[quartile if quartile else "unknown"] += 1
        else:
            ep["citedby_count"] = None
            ep["issn"]          = None
            ep["quartile"]      = None

        enriched.append(ep)

    OUT_FILE.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── Summary ───────────────────────────────────────────────────────────────
    total_scopus  = sum(1 for p in enriched if "SCOPUS" in p.get("index_name","").upper())
    with_cited    = sum(1 for p in enriched if p.get("citedby_count") is not None)
    with_quartile = sum(1 for p in enriched if p.get("quartile"))
    total_cited   = sum(p.get("citedby_count") or 0 for p in enriched)

    print(f"\n✓ Enriched output saved → {OUT_FILE}")
    print(f"  Scopus pubs:          {total_scopus}")
    print(f"  With citation count:  {with_cited}")
    print(f"  With quartile:        {with_quartile}")
    print(f"  Total citations:      {total_cited:,}")
    print(f"  Quartile breakdown:   {q_counts}")


if __name__ == "__main__":
    main()
