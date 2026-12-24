"""
preserve_prime_non_expert.py
============================
Extracts and preserves staff, publications, and grants from official UiTM
Data Pencapaian (PRIME/IRES) Excel workbooks for FKM Selangor staff who are
NOT in data/members.csv (e.g. retired/former staff whose UiTM Expert profiles
no longer exist, or cross-faculty PIs holding FKM-tagged grants).

Outputs:
  data/alumni_members.csv        — roster of former/retired full-time/contract FKM academics
  data/preserved_non_expert.json — preserved publications & grants for non-Expert staff

Usage:
    python scripts/preserve_prime_non_expert.py "path/to/Data Pencapaian (Okt 2026).xlsx" [older.xlsx ...]
"""

import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import openpyxl

REPO = Path(__file__).parent.parent
MEMBERS_CSV = REPO / "data" / "members.csv"
ALUMNI_CSV = REPO / "data" / "alumni_members.csv"
PRESERVED_JSON = REPO / "data" / "preserved_non_expert.json"

SELANGOR_CAMPUSES = {
    "UITM KAMPUS SHAH ALAM",
    "UITM KAMPUS SUNGAI BULOH",
    "UITM KAMPUS DENGKIL",
    "UITM KAMPUS PUNCAK ALAM",
    "UITM KAMPUS PUNCAK PERDANA",
}
ACAD_KW = ("PROFESOR", "PROF.", "PENSYARAH", "FELLOW", "FELO")
PT_KW = ("SAMBILAN", "JEMPUTAN", "VISITING", "PENOLONG PENSYARAH")


def norm_name(n: str) -> str:
    n = (n or "").upper().strip()
    n = re.sub(r"\([^)]*\)", " ", n)
    n = re.sub(r"\b(PROF|DR|IR|TS|HJ|HAJI|HJH|DATUK|DATO'?|EN|PN|CIK|SR)\b\.?", " ", n)
    n = re.sub(r"\bBINTI\b", "BT", n)
    n = re.sub(r"\bBINTE\b", "BT", n)
    n = re.sub(r"\bBIN\b", "B", n)
    n = re.sub(r"[^A-Z0-9\s]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def s(val) -> str:
    return "" if val is None else str(val).strip()


def num_or_none(val) -> float | None:
    if val is None or str(val).strip() == "":
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:
        return None


def find_sheet(wb, candidates: tuple[str, ...]) -> str | None:
    lower_map = {name.lower(): name for name in wb.sheetnames}
    for c in candidates:
        if c.lower() in lower_map:
            return lower_map[c.lower()]
    for name in wb.sheetnames:
        nl = name.lower()
        for c in candidates:
            if nl.startswith(c.lower()):
                return name
    return None


def load_active_members():
    ids, norms, slugs = set(), set(), set()
    with open(MEMBERS_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("staff_id"):
                ids.add(r["staff_id"].strip())
            if r.get("name"):
                norms.add(norm_name(r["name"]))
            if r.get("slug"):
                slugs.add(r["slug"].strip().lower())
    return ids, norms, slugs


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: python scripts/preserve_prime_non_expert.py <Data_Pencapaian_newest.xlsx> [older.xlsx ...]")

    paths = [Path(p) for p in sys.argv[1:]]
    mem_ids, mem_norms, mem_slugs = load_active_members()

    staff_by_norm = defaultdict(list)
    preserved_pubs = {}
    preserved_grants = {}
    sources_used = []

    # Open each workbook ONCE (oldest first so newer files overwrite on key collisions)
    for xlsx_path in reversed(paths):
        tag = xlsx_path.stem
        sources_used.append(xlsx_path.name)
        print(f"Reading {xlsx_path.name}...", flush=True)
        wb = openpyxl.load_workbook(str(xlsx_path), read_only=True, data_only=True)

        # 1. Staff sheet (identify non-Expert FKM Selangor staff first)
        local_alumni_norms, local_alumni_ids = set(), set()
        staf_sheet = find_sheet(wb, ("Staf", "AllStaf"))
        if staf_sheet:
            ws = wb[staf_sheet]
            rows = ws.iter_rows(values_only=True)
            hdr = [s(h).upper() for h in next(rows)]
            idx = {h: i for i, h in enumerate(hdr)}
            for r in rows:
                perm = s(r[idx["PERMENANT FACULTY"]]) if "PERMENANT FACULTY" in idx else ""
                pres = s(r[idx["PRESENT FACULTY"]]) if "PRESENT FACULTY" in idx else ""
                if "KEJURUTERAAN MEKANIKAL" not in perm.upper() and "KEJURUTERAAN MEKANIKAL" not in pres.upper():
                    continue
                pres_u = pres.upper()
                if pres_u.startswith("UITM KAMPUS") and pres_u not in SELANGOR_CAMPUSES:
                    continue
                if pres_u == "PUSAT ASASI UITM":
                    continue
                nm = s(r[idx["FULLNAME"]]) if "FULLNAME" in idx else ""
                sid = s(r[idx["STAFFID"]]) if "STAFFID" in idx else ""
                em = s(r[idx["EMAIL"]]).lower() if "EMAIL" in idx else ""
                em_u = em.split("@")[0] if "@" in em else ""
                nn = norm_name(nm)
                if not nn or sid in mem_ids or nn in mem_norms or (em_u and em_u in mem_slugs):
                    continue
                pos = s(r[idx["POSITION"]]) if "POSITION" in idx else ""
                staff_by_norm[nn].append({
                    "source": tag,
                    "staff_id": sid,
                    "name": nm,
                    "year_start": s(r[idx["YEAR START"]])[:10] if "YEAR START" in idx else "",
                    "gred": s(r[idx["GRED GAJI"]]) if "GRED GAJI" in idx else "",
                    "email": em,
                    "perm": perm,
                    "pres": pres,
                    "position": pos,
                })
                if any(k in pos.upper() for k in ACAD_KW) and not any(pk in pos.upper() for pk in PT_KW):
                    local_alumni_norms.add(nn)
                    if sid:
                        local_alumni_ids.add(sid)

        # 2. Publications sheet
        pub_sheet = find_sheet(wb, ("Penerbitan", "AllPub"))
        if pub_sheet:
            ws = wb[pub_sheet]
            rows = ws.iter_rows(values_only=True)
            hdr = [s(h).upper() for h in next(rows)]
            idx = {h: i for i, h in enumerate(hdr)}
            c_sid = idx.get("STAFF_STUDENT_ID", idx.get("STAFF_ID"))
            c_jh = idx.get("JABATAN HAKIKI", idx.get("PERMANENT DEPARTMENT"))
            c_kp = idx.get("KAMPUS", idx.get("NEGERI"))
            for r in rows:
                jh = s(r[c_jh]).upper() if c_jh is not None else ""
                kp = s(r[c_kp]).upper() if c_kp is not None else ""
                acat = s(r[idx["AUTHOR_CATEGORY_NAME"]]).upper() if "AUTHOR_CATEGORY_NAME" in idx else ""
                nm = s(r[idx["NAME"]]) if "NAME" in idx else ""
                sid = s(r[c_sid]) if c_sid is not None else ""
                nn = norm_name(nm)
                if not nn:
                    continue
                in_fkm_sel = (jh == "FAKULTI KEJURUTERAAN MEKANIKAL" and "SELANGOR" in kp and "ACADEMIC" in acat)
                is_non_member = (sid not in mem_ids and nn not in mem_norms)
                if is_non_member and in_fkm_sel:
                    ref = s(r[idx["REF_NO"]]) if "REF_NO" in idx else ""
                    grp = s(r[idx["PUB_GROUP_NAME"]]) if "PUB_GROUP_NAME" in idx else ""
                    preserved_pubs[(ref, sid or nn)] = {
                        "source": tag,
                        "staff_id": sid,
                        "name": nm,
                        "pub_id": s(r[idx["PUB_ID"]]) if "PUB_ID" in idx else "",
                        "ref": ref,
                        "title": s(r[idx["TITLE"]]) if "TITLE" in idx else "",
                        "sub_title": s(r[idx["SUB_TITLE"]]) if "SUB_TITLE" in idx else "",
                        "date": s(r[idx["PUB_DATE"]])[:10] if "PUB_DATE" in idx else "",
                        "type": s(r[idx["PUBLICATION_TYPE"]]) if "PUBLICATION_TYPE" in idx else "",
                        "group": grp,
                        "indexed": "INDEXED" in grp.upper(),
                        "index_name": s(r[idx["INDEX_NAME"]]) if "INDEX_NAME" in idx else "",
                        "jcr_quartile": s(r[idx["JCR_QUARTILE"]]) if "JCR_QUARTILE" in idx else "",
                        "author_type": s(r[idx["AUTHOR_TYPE_NAME"]]) if "AUTHOR_TYPE_NAME" in idx else "",
                        "author_order": s(r[idx["AUTHOR_ORDER"]]) if "AUTHOR_ORDER" in idx else "",
                        "doi": s(r[idx["DOI"]]) if "DOI" in idx else "",
                        "url": s(r[idx["URL"]]) if "URL" in idx else "",
                        "authors": s(r[idx["AUTHORS"]]) if "AUTHORS" in idx else "",
                        "external_authors": s(r[idx["EXTERNAL_AUTHORS"]]) if "EXTERNAL_AUTHORS" in idx else "",
                    }

        # 3. Grant sheets (PI & Grant Acquisition)
        for candidates, kind in [(("Penyelidik Utama", "AllPI"), "PI"), (("Geran", "AllGrant"), "GrantAcquisition")]:
            gs = find_sheet(wb, candidates)
            if not gs:
                continue
            ws = wb[gs]
            rows = ws.iter_rows(values_only=True)
            hdr = [s(h).upper() for h in next(rows)]
            idx = {h: i for i, h in enumerate(hdr)}
            for r in rows:
                jh = s(r[idx["JABATAN HAKIKI"]]).upper() if "JABATAN HAKIKI" in idx else ""
                neg = s(r[idx["NEGERI"]]).upper() if "NEGERI" in idx else ""
                nm = s(r[idx["KETUA PROJEK"]]) if "KETUA PROJEK" in idx else ""
                sid = s(r[idx["STAFF NO."]]) if "STAFF NO." in idx else ""
                nn = norm_name(nm)
                if not nn:
                    continue
                in_fkm_sel = (jh == "FAKULTI KEJURUTERAAN MEKANIKAL" and "SELANGOR" in neg)
                is_non_member = (sid not in mem_ids and nn not in mem_norms)
                if is_non_member and in_fkm_sel:
                    fno = s(r[idx["NO. FAIL"]]) if "NO. FAIL" in idx else ""
                    sm = s(r[idx["TARIKH MULA"]])[:10] if "TARIKH MULA" in idx else ""
                    st = s(r[idx["TARIKH TAMAT"]])[:10] if "TARIKH TAMAT" in idx else ""
                    preserved_grants[(fno, sid or nn, kind)] = {
                        "source": tag,
                        "record_kind": kind,
                        "staff_id": sid,
                        "name": nm,
                        "file_no": fno,
                        "title": s(r[idx["TAJUK PENYELIDIKAN"]]) if "TAJUK PENYELIDIKAN" in idx else "",
                        "grant_name": s(r[idx["NAMA GERAN"]]) if "NAMA GERAN" in idx else "",
                        "sponsor": s(r[idx["PENAJA"]]) if "PENAJA" in idx else "",
                        "level": s(r[idx["KATEGORI PENAJA"]]) if "KATEGORI PENAJA" in idx else "",
                        "role": "PRINCIPAL INVESTIGATOR",
                        "date_start": sm,
                        "date_end": st,
                        "year_start": int(sm[:4]) if sm[:4].isdigit() else None,
                        "year_end": int(st[:4]) if st[:4].isdigit() else None,
                        "cost": num_or_none(r[idx["PERUNTUKKAN DILULUSKAN (RM)"]]) if "PERUNTUKKAN DILULUSKAN (RM)" in idx else None,
                        "status": s(r[idx["STATUS"]]) if "STATUS" in idx else "ACTIVE",
                        "department_hakiki": jh,
                        "department_sekarang": s(r[idx["JABATAN SEKARANG"]]) if "JABATAN SEKARANG" in idx else "",
                        "negeri": neg,
                    }

        wb.close()
        print(f"  done {xlsx_path.name}", flush=True)

    # Assemble alumni roster
    alumni = []
    for nn, recs in staff_by_norm.items():
        all_pos = [x["position"] for x in recs]
        if not any(any(k in p.upper() for k in ACAD_KW) and not any(pk in p.upper() for pk in PT_KW) for p in all_pos):
            continue
        recs.sort(key=lambda x: (
            "SAMBILAN" in x["position"].upper(),
            x["staff_id"].startswith(("900", "8")),
            x["staff_id"],
        ))
        primary = recs[0]
        ids = list(dict.fromkeys(x["staff_id"] for x in recs if x["staff_id"]))
        positions = list(dict.fromkeys(x["position"] for x in recs if x["position"]))
        srcs = list(dict.fromkeys(x["source"] for x in recs))
        note = ""
        if "NORHISYAM" in primary["name"].upper():
            note = "Moved to UiTM Kampus Pasir Gudang on Expert"
        elif "WAN MAZLINA" in primary["name"].upper():
            note = "Retired Aug-Oct 2026; rehired part-time (90050601); active 2026 pubs & grants"
        elif primary["pres"].upper() != "FAKULTI KEJURUTERAAN MEKANIKAL":
            note = primary["pres"]
        alumni.append({
            "name": primary["name"],
            "staff_id": primary["staff_id"],
            "alt_staff_ids": ";".join(ids[1:]),
            "position": primary["position"],
            "all_positions": " / ".join(positions),
            "year_start": primary["year_start"],
            "gred": primary["gred"],
            "email": primary["email"],
            "department": primary["pres"],
            "status": "retired_or_former",
            "sources": ";".join(srcs),
            "notes": note,
        })
    alumni.sort(key=lambda x: x["name"].upper())

    pubs_list = sorted(preserved_pubs.values(), key=lambda x: (x["name"], x["date"], x["ref"]))
    grants_list = sorted(preserved_grants.values(), key=lambda x: (x["name"], x["file_no"], x["record_kind"]))

    # Write outputs
    ALUMNI_CSV.parent.mkdir(exist_ok=True)
    fieldnames = [
        "name", "staff_id", "alt_staff_ids", "position", "all_positions",
        "year_start", "gred", "email", "department", "status", "sources", "notes",
    ]
    with open(ALUMNI_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in alumni:
            w.writerow({k: row.get(k, "") for k in fieldnames})

    payload = {
        "_meta": {
            "generated": date.today().isoformat(),
            "sources": list(reversed(sources_used)),
            "note": (
                "Preserved PRIME/IRES records for FKM Selangor staff not present on UiTM Expert "
                "(e.g. retired/former academics or cross-faculty PIs with FKM-tagged grants)."
            ),
            "counts": {
                "alumni_roster": len(alumni),
                "publications": len(pubs_list),
                "grants": len(grants_list),
            },
        },
        "publications": pubs_list,
        "grants": grants_list,
    }
    PRESERVED_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(alumni)} alumni -> {ALUMNI_CSV}")
    print(f"Wrote {len(pubs_list)} pubs, {len(grants_list)} grants -> {PRESERVED_JSON}")
    for p in pubs_list:
        print(f"  PUB   [{p['staff_id']}] {p['name']} | {p['date']} | {p['index_name']} | {p['author_type']} | {p['title'][:55]}")
    for g in grants_list:
        print(f"  GRANT [{g['staff_id']}] {g['name']} | {g['record_kind']} | {g['file_no']} | RM {g['cost'] or 0:,.2f} | {g['title'][:45]}")


if __name__ == "__main__":
    main()
