"""
Sync data/members.csv from the UiTM Expert FKM search results:
  https://expert.uitm.edu.my/expert/search?search=Fakulti%20Kejuruteraan%20Mekanikal

Inclusion rules (FKM Shah Alam / Selangor):
  - Include staff labelled 'FAKULTI KEJURUTERAAN MEKANIKAL'
  - Include staff seconded to non-campus institutes/departments (e.g. MITRANS, SMRI, SRI, JICA, etc.)
  - Include staff at Selangor branch campuses (Shah Alam, Sungai Buloh, Dengkil, Puncak Alam, Puncak Perdana)
  - Exclude non-Selangor branch campuses (e.g. Pasir Gudang, Permatang Pauh, Bukit Besi, Arau, etc.)
  - Exclude explicit exclusions (e.g. PUSAT ASASI UITM / syazuan_latip)

Preserves existing staff_id and notes from data/members.csv when re-run.

Usage:
    python scripts/sync_members_expert.py             # dry-run (shows diff)
    python scripts/sync_members_expert.py --write     # updates data/members.csv
    python scripts/sync_members_expert.py --write --hr-json path/to/staf.json
"""

import argparse
import csv
import json
import re
import time
from collections import Counter
from pathlib import Path

import requests
from bs4 import BeautifulSoup

SEARCH_URL = "https://expert.uitm.edu.my/expert/search"
SEARCH_QUERY = "Fakulti Kejuruteraan Mekanikal"
HEADERS = {
    "User-Agent": "FKM-Dashboard-Bot/1.0 (internal faculty research dashboard; contact halim471@uitm.edu.my)",
    "Accept-Language": "en-US,en;q=0.9",
}
PAGE_DELAY = 0.3

# Campuses inside UiTM Selangor that still report under FKM Selangor
SELANGOR_CAMPUSES = {
    "UITM KAMPUS SHAH ALAM",
    "UITM KAMPUS SUNGAI BULOH",
    "UITM KAMPUS DENGKIL",
    "UITM KAMPUS PUNCAK ALAM",
    "UITM KAMPUS PUNCAK PERDANA",
}

# Explicit department / slug exclusions
EXCLUDED_DEPARTMENTS = {
    "PUSAT ASASI UITM",
}
EXCLUDED_SLUGS = {
    "syazuan_latip",
}


def norm_name(n: str) -> str:
    n = (n or "").upper().strip()
    n = re.sub(r"\([^)]*\)", " ", n)
    n = re.sub(r"\b(PROF|DR|IR|TS|HJ|HAJI|HJH|DATUK|DATO'?|EN|PN|CIK|SR)\b\.?", " ", n)
    n = re.sub(r"\bBINTI\b", "BT", n)
    n = re.sub(r"\bBINTE\b", "BT", n)
    n = re.sub(r"\bBIN\b", "B", n)
    n = re.sub(r"[^A-Z0-9\s]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def is_eligible(item: dict) -> tuple[bool, str]:
    """Return (eligible, reason) for an Expert search record."""
    slug = (item.get("id") or "").strip().lower()
    dept = (item.get("department") or "").strip().upper()

    if slug in EXCLUDED_SLUGS:
        return False, f"excluded slug ({slug})"
    if dept in EXCLUDED_DEPARTMENTS:
        return False, f"excluded department ({dept})"
    if dept.startswith("UITM KAMPUS"):
        if dept in SELANGOR_CAMPUSES:
            return True, f"selangor campus ({dept})"
        return False, f"non-selangor campus ({dept})"
    return True, dept or "FKM"


def fetch_all_expert_fkm() -> list[dict]:
    session = requests.Session()
    session.headers.update(HEADERS)

    items = []
    page = 1
    last_page = None

    while True:
        r = session.get(SEARCH_URL, params={"search": SEARCH_QUERY, "page": page}, timeout=20)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        sc = soup.find("script", {"data-page": True})
        if not sc or not sc.string:
            raise RuntimeError(f"Missing Inertia data-page script on page {page}")

        experts = json.loads(sc.string)["props"]["experts"]
        if last_page is None:
            last_page = experts["last_page"]
            print(f"Expert search '{SEARCH_QUERY}': {experts['total']} results across {last_page} pages", flush=True)

        data = experts.get("data") or []
        items.extend(data)
        if page >= last_page or not experts.get("next_page_url"):
            break
        page += 1
        time.sleep(PAGE_DELAY)

    # Deduplicate by slug
    seen = set()
    deduped = []
    for it in items:
        sid = (it.get("id") or "").strip()
        if sid and sid not in seen:
            seen.add(sid)
            deduped.append(it)
    return deduped


def load_existing_csv(csv_path: Path) -> dict[str, dict]:
    existing = {}
    if not csv_path.exists():
        return existing
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            slug = (row.get("slug") or "").strip()
            if not slug or slug.startswith("#"):
                continue
            # Prefer row with non-900... staff_id if duplicate slug existed
            prev = existing.get(slug)
            sid = (row.get("staff_id") or "").strip()
            if prev is None or (prev.get("staff_id", "").startswith("900") and not sid.startswith("900")):
                existing[slug] = {k: (v or "").strip() for k, v in row.items()}
    return existing


def load_hr_lookup(hr_json: Path | None) -> tuple[dict[str, dict], dict[str, dict]]:
    by_email, by_name = {}, {}
    if not hr_json or not hr_json.exists():
        return by_email, by_name
    rows = json.loads(hr_json.read_text(encoding="utf-8"))
    for r in rows:
        pos = (r.get("position") or "").upper()
        if "SAMBILAN" in pos:
            continue
        em = (r.get("email") or "").split("@")[0].lower().strip()
        if em and em not in by_email:
            by_email[em] = r
        nn = norm_name(r.get("name", ""))
        if nn and nn not in by_name:
            by_name[nn] = r
    return by_email, by_name


def main():
    parser = argparse.ArgumentParser(description="Sync data/members.csv from UiTM Expert FKM search.")
    parser.add_argument("--write", action="store_true", help="Write updated data/members.csv (default: dry run)")
    parser.add_argument("--from-json", type=Path, default=None, help="Use cached Expert search JSON instead of fetching")
    parser.add_argument("--hr-json", type=Path, default=None, help="Optional HR staff JSON to backfill missing staff_id")
    args = parser.parse_args()

    repo_root = Path(__file__).parent.parent
    members_csv = repo_root / "data" / "members.csv"

    if args.from_json:
        all_items = json.loads(args.from_json.read_text(encoding="utf-8"))
        print(f"Loaded {len(all_items)} records from {args.from_json}")
    else:
        all_items = fetch_all_expert_fkm()

    existing = load_existing_csv(members_csv)
    hr_by_email, hr_by_name = load_hr_lookup(args.hr_json)

    eligible_rows = []
    excluded_reasons = Counter()

    for it in all_items:
        ok, reason = is_eligible(it)
        if not ok:
            excluded_reasons[reason] += 1
            continue

        slug = it["id"].strip()
        name = re.sub(r"\s+", " ", (it.get("name") or "").strip())
        dept = (it.get("department") or "").strip()
        pos = (it.get("title") or "").strip()
        email_user = (it.get("email") or "").split("@")[0].lower().strip()

        prev = existing.get(slug, {})
        hr = hr_by_email.get(slug.lower()) or hr_by_email.get(email_user) or hr_by_name.get(norm_name(name)) or {}

        staff_id = prev.get("staff_id") or hr.get("staff_id") or ""
        position = hr.get("position") or prev.get("position") or pos
        notes = prev.get("notes") or (dept if dept.upper() != "FAKULTI KEJURUTERAAN MEKANIKAL" else "")

        eligible_rows.append({
            "name": name,
            "slug": slug,
            "staff_id": staff_id,
            "position": position,
            "notes": notes,
        })

    eligible_rows.sort(key=lambda r: r["name"].upper())

    new_slugs = {r["slug"] for r in eligible_rows}
    old_slugs = set(existing.keys())
    added = sorted(new_slugs - old_slugs)
    removed = sorted(old_slugs - new_slugs)

    print(f"\nEligible FKM Selangor staff : {len(eligible_rows)}")
    print(f"Excluded ({sum(excluded_reasons.values())}):")
    for k, v in excluded_reasons.most_common():
        print(f"  {v:4d}  {k}")

    print(f"\nDiff vs existing {members_csv.name} ({len(old_slugs)} unique slugs):")
    print(f"  + Added   : {len(added)}")
    for s in added:
        row = next(r for r in eligible_rows if r["slug"] == s)
        print(f"      + {s:22s} | {row['staff_id']:8s} | {row['name']} ({row['notes'] or 'FKM'})")
    print(f"  - Removed : {len(removed)}")

    missing_sid = [r for r in eligible_rows if not r["staff_id"]]
    if missing_sid:
        print(f"\nWarning: {len(missing_sid)} staff missing staff_id:")
        for r in missing_sid:
            print(f"  ? {r['slug']} | {r['name']}")

    if not args.write:
        print("\nDry run — pass --write to update data/members.csv")
        return

    with open(members_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["name", "slug", "staff_id", "position", "notes"])
        writer.writeheader()
        writer.writerows(eligible_rows)
    print(f"\nWrote {len(eligible_rows)} staff rows to {members_csv}")


if __name__ == "__main__":
    main()
