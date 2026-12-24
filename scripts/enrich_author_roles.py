"""
Enrich expert_pubs.json with author role (first / corresponding / co-author).

Sources used in order per pub:
  1. Scopus Abstract Retrieval via EZProxy (view=FULL) — full author list + corresp flag
     Requires --ezproxy-cookie from an active UiTM EZProxy browser session.
  2. Scopus Abstract Retrieval direct (EID, no EZProxy) — first author only (default view)
  3. Scopus Search API (title)  — for pubs without EID; uses cited-name comparison
  4. CrossRef (DOI in URL)      — free, exact DOI lookup
  5. OpenAlex (title search)    — free fallback

Role logic (matches FKK methodology):
  For each pub, check every author against staff name:
    "first"         — staff is seq=1
    "corresponding" — staff has @corresp="y" (EZProxy only)
    "co-author"     — staff is listed but not first/corresponding

Usage:
    python scripts/enrich_author_roles.py                                   # dry-run
    python scripts/enrich_author_roles.py --run --api-key KEY               # direct Scopus (first author only)
    python scripts/enrich_author_roles.py --run --api-key KEY \\
        --ezproxy-cookie "remotexs=...; rxs_pub_user_token=..."             # full via EZProxy

Output: docs/data/expert_pubs_enriched.json
  Added fields:
    "author_role":  "first" | "corresponding" | "co-author" | null
    "role_source":  "scopus_ezproxy" | "scopus_eid" | "scopus_search" | "crossref" | "openalex" | null
    "all_authors":  [{seq, name, corresp}]  (EZProxy path only)
"""

import json, time, sys, argparse, re, urllib.request, urllib.parse
from difflib import SequenceMatcher
from pathlib import Path
from collections import Counter

BASE     = Path(__file__).parent.parent
IN_FILE  = BASE / "docs/data/expert_pubs.json"
OUT_FILE = BASE / "docs/data/expert_pubs_enriched.json"

DELAY_SCOPUS   = 0.15   # ~6 req/s
DELAY_FREE     = 0.35   # OpenAlex / CrossRef

EZPROXY_BASE = "https://api-elsevier-com.ezaccess.remotexs.co"
SCOPUS_BASE  = "https://api.elsevier.com"

# ── Name helpers ──────────────────────────────────────────────────────────────

def cited_name(full_name: str) -> str:
    """Generate Scopus indexed-name format: Family F.M."""
    name = re.sub(r'\b(DR|PROF|IR|TS|DR\.|PROF\.)\b', '', full_name, flags=re.I).strip()
    m = re.search(r'\b(bin|binti|bt|bte)\b', name, re.I)
    if m:
        parts = re.split(r'\b(bin|binti|bt|bte)\b', name, flags=re.I)
        given_parts = parts[0].strip().split()
        family = parts[-1].strip()
        initials = '.'.join(w[0].upper() for w in given_parts if w) + '.'
        return f"{family} {initials}"
    words = name.strip().split()
    if len(words) == 1:
        return words[0]
    family = words[-1]
    initials = '.'.join(w[0].upper() for w in words[:-1] if w) + '.'
    return f"{family} {initials}"


def name_sim(a: str, b: str) -> float:
    """Full-name similarity, tolerant of bin/binti."""
    def clean(n):
        n = n.lower()
        n = re.sub(r'\b(bin|binti|bt|bte|al|a/l|a/p)\b', '', n)
        return re.sub(r'\s+', ' ', n).strip()
    return SequenceMatcher(None, clean(a), clean(b)).ratio()


def cited_sim(cited: str, scopus_creator: str) -> float:
    """Compare cited-name style strings case-insensitively."""
    return SequenceMatcher(None, cited.lower(), scopus_creator.lower()).ratio()


def title_sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()

# ── URL parsers ───────────────────────────────────────────────────────────────

def extract_eid(url: str) -> str | None:
    m = re.search(r'eid=(2-s2\.0-\d+)', url or "")
    return m.group(1) if m else None

def extract_doi(url: str) -> str | None:
    m = re.search(r'doi\.org/(.+)', url or "")
    return m.group(1) if m else None

# ── API calls ─────────────────────────────────────────────────────────────────

def _get(url: str, headers: dict = {}) -> dict | None:
    req = urllib.request.Request(url, headers={"Accept": "application/json", **headers})
    for attempt in range(3):
        try:
            resp = urllib.request.urlopen(req, timeout=20)
            return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(30 * (attempt + 1))
            else:
                return None
        except Exception:
            return None
    return None


def _extract_authors_full(data: dict) -> list[dict]:
    """Extract all authors with seq + corresp from view=FULL response."""
    groups = data["abstracts-retrieval-response"]["item"]["bibrecord"]["head"]["author-group"]
    if isinstance(groups, dict):
        groups = [groups]
    authors = []
    for g in groups:
        auths = g.get("author", [])
        if isinstance(auths, dict):
            auths = [auths]
        for a in auths:
            authors.append({
                "seq": int(a.get("@seq", 99)),
                "name": f"{a.get('ce:given-name','')} {a.get('ce:surname','')}".strip(),
                "corresp": a.get("@corresp") == "y",
            })
    authors.sort(key=lambda x: x["seq"])
    return authors


def source_scopus_ezproxy(eid: str, api_key: str, staff_name: str, cookie: str) -> tuple[str | None, list]:
    """Full author list via EZProxy (view=FULL). Returns (role, all_authors)."""
    url = f"{EZPROXY_BASE}/content/abstract/eid/{eid}?view=FULL&apiKey={api_key}&httpAccept=application/json"
    data = _get(url, headers={"Cookie": cookie})
    if not data:
        return None, []
    try:
        authors = _extract_authors_full(data)
        for a in authors:
            sim = name_sim(staff_name, a["name"])
            if sim >= 0.65:
                if a["seq"] == 1:
                    return "first", authors
                if a["corresp"]:
                    return "corresponding", authors
                return "co-author", authors
        return "co-author", authors  # listed but no match — fallback
    except Exception:
        return None, []


def source_scopus_eid(eid: str, api_key: str, staff_name: str) -> str | None:
    """First author only from direct Scopus (default view, no EZProxy)."""
    data = _get(f"{SCOPUS_BASE}/content/abstract/eid/{eid}?apiKey={api_key}&httpAccept=application/json")
    if not data:
        return None
    try:
        creators = data["abstracts-retrieval-response"]["coredata"]["dc:creator"]["author"]
        if isinstance(creators, dict):
            creators = [creators]
        fa = creators[0]
        fa_name = f"{fa.get('ce:given-name','')} {fa.get('ce:surname','')}".strip()
        return "first" if name_sim(staff_name, fa_name) >= 0.65 else "co-author"
    except Exception:
        return None


def source_scopus_search(title: str, api_key: str, staff_cited: str) -> tuple[str | None, str | None]:
    """Search Scopus by title, compare dc:creator (indexed format) with cited name."""
    q = urllib.parse.quote(f'TITLE("{title[:100]}")')
    data = _get(
        f"https://api.elsevier.com/content/search/scopus?query={q}&count=1"
        f"&apiKey={api_key}&httpAccept=application/json&field=eid,dc:title,dc:creator"
    )
    if not data:
        return None, None
    entries = data.get("search-results", {}).get("entry", [])
    if not entries or not entries[0].get("dc:title"):
        return None, None
    entry = entries[0]
    if title_sim(title, entry.get("dc:title", "")) < 0.80:
        return None, None
    creator = entry.get("dc:creator", "") or ""
    eid = entry.get("eid")
    role = "first" if cited_sim(staff_cited, creator) >= 0.75 else "co-author"
    return role, eid


def source_crossref(doi: str, staff_name: str) -> str | None:
    data = _get(f"https://api.crossref.org/works/{doi}")
    if not data:
        return None
    authors = data.get("message", {}).get("author", [])
    if not authors:
        return None
    fa = authors[0]
    fa_name = f"{fa.get('given','')} {fa.get('family','')}".strip()
    return "first" if name_sim(staff_name, fa_name) >= 0.65 else "co-author"


def source_openalex(title: str, staff_name: str) -> str | None:
    q = urllib.parse.quote(title[:100])
    data = _get(
        f"https://api.openalex.org/works?search={q}&per-page=1"
        f"&select=title,authorships",
        headers={"User-Agent": "FKM-Dashboard-Research/1.0"}
    )
    if not data:
        return None
    results = data.get("results", [])
    if not results:
        return None
    work = results[0]
    if title_sim(title, work.get("title", "")) < 0.85:
        return None
    auths = work.get("authorships", [])
    first = next((a for a in auths if a.get("author_position") == "first"), None)
    if not first:
        return None
    oa_name = first.get("author", {}).get("display_name", "")
    return "first" if name_sim(staff_name, oa_name) >= 0.65 else "co-author"

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--ezproxy-cookie", default="", help="Cookie string from active EZProxy browser session")
    args = parser.parse_args()

    pubs = json.loads(IN_FILE.read_text(encoding="utf-8"))
    indexed = [p for p in pubs if p.get("indexed")]
    with_eid   = sum(1 for p in indexed if extract_eid(p.get("url", "")))
    with_doi   = sum(1 for p in indexed if not extract_eid(p.get("url","")) and extract_doi(p.get("url","")))
    remainder  = len(indexed) - with_eid - with_doi

    print(f"Indexed pubs: {len(indexed)}")
    print(f"  Scopus EID  : {with_eid}  → Scopus Abstract Retrieval")
    print(f"  No EID      : {len(indexed)-with_eid}  → Scopus Search + CrossRef + OpenAlex")
    print(f"    DOI       : {with_doi}  → CrossRef")
    print(f"    Other/None: {remainder-with_doi}  → Scopus Search / OpenAlex")

    ezproxy = bool(args.ezproxy_cookie)
    print(f"\nEZProxy: {'YES — first + corresponding author' if ezproxy else 'NO  — first author only'}")
    if not args.run:
        est = (with_eid * DELAY_SCOPUS + (len(indexed) - with_eid) * (DELAY_SCOPUS + DELAY_FREE)) / 60
        print(f"Dry run — pass --run --api-key KEY [--ezproxy-cookie '...'] to enrich. Est. time: {est:.0f} min")
        return

    if not args.api_key:
        print("Error: --api-key required"); sys.exit(1)

    # Load or init
    if OUT_FILE.exists():
        enriched_list = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        done_refs = {p["ref"] for p in enriched_list if p.get("author_role") is not None}
        print(f"Resuming: {len(done_refs)} already resolved")
    else:
        enriched_list = pubs[:]
        done_refs = set()

    enriched_map = {p["ref"]: p for p in enriched_list}
    todo = [p for p in indexed if p["ref"] not in done_refs]
    print(f"To process: {len(todo)}")

    resolved = skipped = 0

    for i, pub in enumerate(todo):
        ref        = pub["ref"]
        title      = pub["title"]
        staff_name = pub.get("name", "")
        staff_cited = cited_name(staff_name)
        url         = pub.get("url", "") or ""

        role   = None
        source = None
        eid    = extract_eid(url)
        doi    = extract_doi(url)

        # 1a. Scopus EZProxy (view=FULL — first + corresponding author)
        if eid and args.ezproxy_cookie:
            role, all_authors = source_scopus_ezproxy(eid, args.api_key, staff_name, args.ezproxy_cookie)
            if role:
                source = "scopus_ezproxy"
                enriched_map[ref]["scopus_eid"] = eid
                enriched_map[ref]["all_authors"] = all_authors
            time.sleep(DELAY_SCOPUS)

        # 1b. Scopus EID direct (first author only, no EZProxy)
        if eid and role is None:
            role = source_scopus_eid(eid, args.api_key, staff_name)
            if role:
                source = "scopus_eid"
                enriched_map[ref]["scopus_eid"] = eid
            time.sleep(DELAY_SCOPUS)

        # 2. Scopus Search (no EID, or EID failed)
        if role is None:
            role, found_eid = source_scopus_search(title, args.api_key, staff_cited)
            if role:
                source = "scopus_search"
                if found_eid:
                    enriched_map[ref]["scopus_eid"] = found_eid
            time.sleep(DELAY_SCOPUS)

        # 3. CrossRef (DOI)
        if role is None and doi:
            role = source_crossref(doi, staff_name)
            if role:
                source = "crossref"
            time.sleep(DELAY_FREE)

        # 4. OpenAlex fallback (skipped — low hit rate for FKM papers)
        # if role is None:
        #     role = source_openalex(title, staff_name)
        #     if role: source = "openalex"
        #     time.sleep(DELAY_FREE)

        enriched_map[ref]["author_role"]  = role
        enriched_map[ref]["role_source"]  = source
        if role:
            resolved += 1
        else:
            skipped += 1

        if (i + 1) % 100 == 0 or (i + 1) == len(todo):
            OUT_FILE.write_text(
                json.dumps(list(enriched_map.values()), ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            pct = (i + 1) / len(todo) * 100
            print(f"  [{i+1}/{len(todo)} {pct:.0f}%] resolved={resolved} unresolved={skipped}", flush=True)

    print(f"\nDone. Resolved: {resolved} | Unresolved (null): {skipped}")
    roles   = Counter(p.get("author_role")  for p in enriched_map.values() if p.get("author_role"))
    sources = Counter(p.get("role_source")  for p in enriched_map.values() if p.get("role_source"))
    print("Roles  :", dict(roles))
    print("Sources:", dict(sources))


if __name__ == "__main__":
    main()


if __name__ == "__main__":
    main()
