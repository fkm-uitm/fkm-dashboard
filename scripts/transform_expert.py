"""
Transform data/profiles_raw.json (scraper output) into dashboard-ready JSON files
in docs/data/:

  expert_staff.json      — one record per staff member (h-index, counts)
  expert_pubs.json       — flat list of all publications
  expert_grants.json     — flat list of all individual grants
  expert_summary.json    — aggregate totals

Usage:
    python scripts/transform_expert.py
"""

import json
import sys
from pathlib import Path
from datetime import date

REPO      = Path(__file__).parent.parent
RAW       = REPO / "data" / "profiles_raw.json"
PRESERVED = REPO / "data" / "preserved_non_expert.json"
OUT       = REPO / "docs" / "data"
PHOTO_DIR = REPO / "docs" / "images" / "staff"
OUT.mkdir(parents=True, exist_ok=True)

# Enrichment fields to preserve across scrape runs (not re-fetched every day)
ENRICH_FIELDS = ("citedby_count", "issn", "quartile", "citescore",
                 "wos_quartile", "wos_category", "wos_cited",
                 "_is_corresponding", "_is_first_author")

INDEXED_TYPES = {"JOURNAL", "PROCEEDING"}
SWE_INDEXES   = {"SCOPUS", "WEB OF SCIENCE", "ERA"}


def photo_path(slug: str, photo_url: str) -> str:
    for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
        f = PHOTO_DIR / f"{slug}{ext}"
        if f.exists():
            return f"images/staff/{slug}{ext}"
    return ""


def infer_index_name(url: str) -> str:
    """Infer the database index (Scopus/WoS/MyCite/ERA) from a publication URL."""
    u = (url or "").lower()
    if "scopus" in u:
        return "SCOPUS"
    if "webofscience" in u or "/wos/" in u:
        return "WEB OF SCIENCE"
    if any(x in u for x in ("mysitasi", "mycite", "myjms.mohe", "gaexcellence",
                             "msocialsciences", "advanced-jes.com", "aijbes", "ijemp", "ijriss")):
        return "MYCITE"
    if any(x in u for x in ("/era", "eraportal", "hrmars.com", "aiaer.net",
                             "online.library.uitm.edu.my/era",
                             "library.uitm.edu.my/research/scholar-legitimate")):
        return "ERA"
    return "OTHER"


def main():
    if not RAW.exists():
        _print(f"ERROR: {RAW} not found. Run scraper_expert.py first.")
        sys.exit(1)

    profiles: list[dict] = json.loads(RAW.read_text(encoding="utf-8"))
    _print(f"Loaded {len(profiles)} profiles")

    if len(profiles) < 10:
        _print(f"ERROR: Only {len(profiles)} profiles in raw data (expected ≥ 10) — aborting to protect published data.")
        sys.exit(1)

    staff_rows = []
    pub_rows   = []
    grant_rows = []
    sv_rows    = []
    con_rows   = []

    for p in profiles:
        slug = p.get("slug", "")

        # ── publications list ─────────────────────────────────────────────
        raw_pubs = p.get("publications", [])

        # Count unique journal+proceeding titles (dedup co-authored, exclude books)
        indexed_titles = {
            pub.get("title", "").strip().lower()
            for pub in raw_pubs
            if "INDEXED" in pub.get("group", "").upper()
            and pub.get("type", "").upper() in INDEXED_TYPES
            and pub.get("title", "").strip()
        }
        indexed_count = len(indexed_titles)

        # Scopus/WoS/ERA only — matches PRIME methodology (excludes MyCite)
        swe_titles = {
            pub.get("title", "").strip().lower()
            for pub in raw_pubs
            if "INDEXED" in pub.get("group", "").upper()
            and pub.get("type", "").upper() in INDEXED_TYPES
            and pub.get("title", "").strip()
            and infer_index_name(pub.get("url", "")) in SWE_INDEXES
        }
        swe_count   = len(swe_titles)
        other_count = p.get("pubs_other", 0)

        # ── staff record ──────────────────────────────────────────────────
        staff_rows.append({
            "slug":               slug,
            "name":               p.get("name", ""),
            "profile_status":     p.get("profile_status", "active"),
            "email":              p.get("email", ""),
            "position":           p.get("position", ""),
            "department":         "FAKULTI KEJURUTERAAN MEKANIKAL",
            "service_date":       p.get("service_date", ""),
            "h_scopus":           p.get("h_scopus"),
            "h_wos":              p.get("h_wos"),
            "h_gs":               p.get("h_gs"),
            "scopus_id":          p.get("scopus_id", ""),
            "scholar_id":         p.get("scholar_id", ""),
            "orcid":              p.get("orcid", ""),
            "photo":              photo_path(slug, p.get("photo_url", "")),
            "grants_intl_active":    p.get("grants_intl_active", 0),
            "grants_intl_completed": p.get("grants_intl_completed", 0),
            "grants_natl_active":    p.get("grants_natl_active", 0),
            "grants_natl_completed": p.get("grants_natl_completed", 0),
            "grants_total":          len(p.get("grants", [])),
            "grants_active":         sum(1 for g in p.get("grants", []) if g.get("status", "").upper() == "ACTIVE"),
            "pubs_indexed":          indexed_count,
            "pubs_scopus_wos_era":   swe_count,
            "pubs_other":            other_count,
            "pubs_total":            indexed_count + other_count,
            "phd_graduated":         p.get("phd_graduated", 0),
            "phd_ongoing":           p.get("phd_ongoing", 0),
            "master_graduated":      p.get("master_graduated", 0),
            "master_ongoing":        p.get("master_ongoing", 0),
            "consultancy_appointed": p.get("consultancy_appointed", 0),
            "consultancy_completed": p.get("consultancy_completed", 0),
        })

        # ── publications ──────────────────────────────────────────────────
        for pub in raw_pubs:
            group = pub.get("group", "")
            pub_rows.append({
                "slug":       slug,
                "name":       p.get("name", ""),
                "ref":        pub.get("ref", ""),
                "title":      pub.get("title", ""),
                "date":       pub.get("date", ""),
                "type":       pub.get("type", ""),
                "group":      group,
                "indexed":    "INDEXED" in group.upper(),
                "index_name": infer_index_name(pub.get("url", "")),
                "url":        pub.get("url", ""),
            })

        # ── supervision ───────────────────────────────────────────────────
        sv = p.get("supervision", {})
        for category, entries in sv.items():
            for e in (entries or []):
                sv_rows.append({
                    "slug":          slug,
                    "staff_name":    p.get("name", ""),
                    "category":      category,
                    "matric":        e.get("matric", ""),
                    "student_name":  e.get("name", ""),
                    "programme":     e.get("programme", ""),
                    "level":         e.get("level", ""),
                    "title":         e.get("title", ""),
                    "intake":        e.get("intake", ""),
                    "main_supervisor": e.get("main_supervisor", ""),
                    "status":        e.get("status", ""),
                    "graduated_sem": e.get("graduated_sem", ""),
                })

        # ── consultancy ───────────────────────────────────────────────────
        con = p.get("consultancy", {})
        for category, entries in con.items():
            for e in (entries or []):
                con_rows.append({
                    "slug":       slug,
                    "staff_name": p.get("name", ""),
                    "category":   category,
                    "file_no":    e.get("file_no", ""),
                    "title":      e.get("title", ""),
                    "client":     e.get("client", ""),
                    "type":       e.get("type", ""),
                    "role":       e.get("role", ""),
                    "cost_rm":    e.get("cost_rm"),
                    "year_start": e.get("year_start"),
                    "year_end":   e.get("year_end"),
                    "status":     e.get("status", ""),
                })

        # ── grants ────────────────────────────────────────────────────────
        for g in p.get("grants", []):
            grant_rows.append({
                "slug":       slug,
                "name":       p.get("name", ""),
                "title":      g.get("title", ""),
                "level":      g.get("level", ""),
                "file_no":    g.get("file_no", ""),
                "year_start": g.get("year_start"),
                "year_end":   g.get("year_end"),
                "grant_name": g.get("grant_name", ""),
                "grant_code": g.get("grant_code", ""),
                "role":       g.get("role", ""),
                "cost":       g.get("cost"),
                "status":     g.get("status", ""),
            })

    # ── merge preserved non-Expert PRIME/IRES records (retired/former staff) ─
    if PRESERVED.exists():
        pres = json.loads(PRESERVED.read_text(encoding="utf-8"))
        seen_pub_keys = {
            (r.get("ref", "").strip().upper(), r.get("name", "").strip().upper())
            for r in pub_rows if r.get("ref")
        }
        seen_grant_keys = {
            (r.get("file_no", "").strip().upper(), r.get("name", "").strip().upper())
            for r in grant_rows if r.get("file_no")
        }
        added_pubs = 0
        for pp in pres.get("publications", []):
            pk = (pp.get("ref", "").strip().upper(), pp.get("name", "").strip().upper())
            if pk[0] and pk in seen_pub_keys:
                continue
            seen_pub_keys.add(pk)
            idx_name = (pp.get("index_name") or "").strip().upper() or infer_index_name(pp.get("url", ""))
            if "ERA" in idx_name:
                idx_name = "ERA"
            pub_rows.append({
                "slug":         f"prime_{pp.get('staff_id') or 'unknown'}",
                "name":         pp.get("name", ""),
                "ref":          pp.get("ref", ""),
                "title":        pp.get("title", ""),
                "date":         pp.get("date", ""),
                "type":         pp.get("type", ""),
                "group":        pp.get("group", ""),
                "indexed":      bool(pp.get("indexed")),
                "index_name":   idx_name,
                "url":          pp.get("url", ""),
                "author_type":  pp.get("author_type", ""),
                "jcr_quartile": pp.get("jcr_quartile", ""),
                "doi":          pp.get("doi", ""),
                "source":       "prime_preserved",
            })
            added_pubs += 1

        added_grants = 0
        for pg in pres.get("grants", []):
            gk = (pg.get("file_no", "").strip().upper(), pg.get("name", "").strip().upper())
            if gk[0] and gk in seen_grant_keys:
                continue
            seen_grant_keys.add(gk)
            grant_rows.append({
                "slug":       f"prime_{pg.get('staff_id') or 'unknown'}",
                "name":       pg.get("name", ""),
                "title":      pg.get("title", ""),
                "level":      pg.get("level", ""),
                "file_no":    pg.get("file_no", ""),
                "year_start": pg.get("year_start"),
                "year_end":   pg.get("year_end"),
                "grant_name": pg.get("grant_name", ""),
                "grant_code": "",
                "role":       pg.get("role", "PRINCIPAL INVESTIGATOR"),
                "cost":       pg.get("cost"),
                "status":     pg.get("status", "ACTIVE"),
                "source":     "prime_preserved",
            })
            added_grants += 1
        _print(f"Merged preserved non-Expert PRIME records: +{added_pubs} pubs, +{added_grants} grants")

    # ── summary ───────────────────────────────────────────────────────────
    # Global unique counts (not sum of per-staff — avoids co-author double-counting)
    all_indexed_titles = {
        r["title"].strip().lower()
        for r in pub_rows
        if r.get("indexed") and r.get("type", "").upper() in INDEXED_TYPES
        and r.get("title", "").strip()
    }
    all_swe_titles = {
        r["title"].strip().lower()
        for r in pub_rows
        if r.get("indexed") and r.get("type", "").upper() in INDEXED_TYPES
        and r.get("title", "").strip()
        and r.get("index_name", "") in SWE_INDEXES
    }
    summary = {
        "generated":                 date.today().isoformat(),
        "staff_count":               len(staff_rows),
        "pubs_indexed_total":        len(all_indexed_titles),
        "pubs_scopus_wos_era_total": len(all_swe_titles),
        "pubs_other_total":          sum(s["pubs_other"]   for s in staff_rows),
        "grants_active":             len({g["file_no"] for g in grant_rows if (g.get("status") or "").upper() == "ACTIVE" and g.get("file_no","").strip()}),
        "grants_total":              len({g["file_no"] for g in grant_rows if g.get("file_no","").strip()}),
        "h_scopus_avg":              _avg([s["h_scopus"] for s in staff_rows if s["h_scopus"] is not None]),
        "phd_total":                 sum(s["phd_graduated"] + s["phd_ongoing"] for s in staff_rows),
        "master_total":              sum(s["master_graduated"] + s["master_ongoing"] for s in staff_rows),
        "consultancy_total":         sum(s["consultancy_completed"] for s in staff_rows),
    }

    # ── row count guard ───────────────────────────────────────────────────
    if len(staff_rows) < 10:
        _print(f"ERROR: Only {len(staff_rows)} staff records produced (expected ≥ 10) — aborting.")
        sys.exit(1)

    # ── preserve enrichment from previous run ────────────────────────────
    # Build lookup from existing enriched file keyed by (slug, ref/title)
    enriched_path = OUT / "expert_pubs_enriched.json"
    enrich_lookup: dict = {}
    if enriched_path.exists():
        try:
            existing = json.loads(enriched_path.read_text(encoding="utf-8"))
            for ep in existing:
                key = (ep.get("slug", ""), ep.get("ref") or ep.get("title", "").strip().lower())
                enrich_lookup[key] = {f: ep[f] for f in ENRICH_FIELDS if f in ep}
            _print(f"Enrichment lookup: {len(enrich_lookup)} entries loaded from previous run")
        except Exception as e:
            _print(f"[warn] Could not load existing enriched file: {e}")

    carried = 0
    for row in pub_rows:
        key = (row.get("slug", ""), row.get("ref") or row.get("title", "").strip().lower())
        if key in enrich_lookup:
            row.update(enrich_lookup[key])
            carried += 1
    _print(f"Enrichment carried forward: {carried}/{len(pub_rows)} pubs")

    # ── deduplicate grants by file_no before writing ──────────────────────
    seen_fnos = set()
    unique_grant_rows = []
    for g in grant_rows:
        fno = (g.get("file_no") or "").strip()
        if fno:
            if fno in seen_fnos:
                continue
            seen_fnos.add(fno)
        unique_grant_rows.append(g)

    # ── write ─────────────────────────────────────────────────────────────
    _write("expert_staff.json",        staff_rows)
    _write("expert_pubs.json",         pub_rows)
    _write("expert_pubs_enriched.json", pub_rows)  # keep enriched in sync
    _write("expert_grants.json",       unique_grant_rows)
    _write("expert_supervision.json",  sv_rows)
    _write("expert_consultancy.json",  con_rows)
    _write("expert_summary.json",      summary)

    _print(f"expert_staff.json       : {len(staff_rows)} records")
    _print(f"expert_pubs.json        : {len(pub_rows)} records")
    _print(f"expert_grants.json      : {len(unique_grant_rows)} records (deduplicated from {len(grant_rows)})")
    _print(f"expert_supervision.json : {len(sv_rows)} records")
    _print(f"expert_consultancy.json : {len(con_rows)} records")
    _print(f"expert_summary.json     : {json.dumps(summary)}")


def _write(filename: str, data):
    path = OUT / filename
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _print(f"-> {path}")


def _print(s: str):
    sys.stdout.buffer.write((s + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()


def _avg(values: list) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


if __name__ == "__main__":
    main()
