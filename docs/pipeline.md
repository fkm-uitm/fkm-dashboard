# FKM Dashboard — Data Pipeline Documentation

## Sources Overview

| Source | Access | Automation |
|---|---|---|
| Expert Portal (expert.uitm.edu.my) | Public scraping | Auto — GitHub Actions weekly |
| Scopus API (api.elsevier.com) | UiTM institutional key | Auto — GitHub Actions weekly |
| Scopus article pages | Browser login required | Manual — maintainer runs locally |
| WoS article pages | Browser login required | Manual — maintainer runs locally |

---

## What Each Source Provides

### Expert Portal
- Staff profiles: name, position, department, h-index (self-reported), Scopus ID, ORCID
- Publications: title, date, type, index name, URL, authors
- Grants: title, year, level, cost, status, role
- Supervision: student name, degree, year, status
- Consultancy: title, client, year

### Scopus API
- Citation count per paper (`citedby_count`)
- Journal ISSN
- CiteScore-based quartile per paper (`quartile`: Q1–Q4)
  - Based on Elsevier CiteScore, NOT JCR (Web of Science)
  - Uses best percentile across subject areas for the publication year

### Scopus Page Scraper
- Corresponding author name and email
- Full author sequence list

### WoS Page Scraper
- Corresponding author name and email
- Full author sequence list

---

## Processing Pipeline

```
Expert Portal
  └─► scraper_expert.py     → profiles_raw.json
  └─► transform_expert.py   → expert_staff.json
                               expert_pubs.json
                               expert_grants.json
                               expert_supervision.json
                               expert_consultancy.json
                               expert_summary.json

Scopus API
  └─► enrich_scopus.py      → scopus_abstract_cache.json (citations + ISSN)
                            → journal_quartile_cache.json (quartile per ISSN+year)
                            → expert_pubs_enriched.json  (final enriched pub list)

Page Scrapers (manual)
  └─► scrape_scopus_authors.py → scopus_author_roles.json
  └─► scrape_wos_authors.py    → wos_author_roles.json
  └─► enrich_author_roles.py   → merges into expert_pubs_enriched.json
```

---

## Current Data Coverage

| Data | Count | Coverage |
|---|---|---|
| Active staff | 134 | 100% of active staff |
| Total publications | 7,015 | All in Expert Portal |
| Scopus publications | 2,573 | — |
| With citation count | 2,398 | 93% of Scopus |
| With CiteScore quartile | 2,040 | 79% of Scopus |
| Total citations | 15,078 | From Scopus API |
| Q1 papers (CiteScore) | 128 | — |
| Q2 papers (CiteScore) | 197 | — |
| Grants | 2,001 | All in Expert Portal |
| Total grant value | RM 129M | — |
| Active grants | 313 | RM 26.6M |
| Supervision records | 876 | — |
| Consultancy records | 712 | — |
| With corresponding author | ~1,747 | Scopus + WoS scraped |

---

## Known Limitations

### 1. Active Staff Only
Expert Portal only shows profiles of currently active staff. When a staff member leaves UiTM, their profile is deactivated and their publications, grants, and supervision records are no longer accessible. This means:
- Year-on-year comparisons are understated for earlier years
- The dashboard reflects the current faculty's output, not historical output
- **Mitigation**: None available from Expert Portal. Historical grant data may be partially available from Data Pencapaian (manual request to admin).

### 2. JCR Quartile Not Available (WoS)
Data Pencapaian records `JCR_QUARTILE` from Web of Science's Journal Citation Reports. This dashboard uses **CiteScore Quartile from Scopus** instead, which is a different ranking system. They are not equivalent:
- A journal can have different quartiles in JCR vs CiteScore
- MyRA and some university KPIs specifically reference JCR quartile
- **Blocker**: Requires Clarivate InCites API (paid subscription, separate from UiTM Scopus access)
- **What we provide**: CiteScore quartile, clearly labelled — useful for internal benchmarking but not a direct substitute for JCR

### 3. WoS Citation Count Not Available
Web of Science does not offer a free public API for citation counts. The free WoS Starter API does not include times-cited data and has a 50 requests/day limit.
- **Workaround considered**: OpenAlex title matching (~58% hit rate) — rejected due to incomplete coverage
- **Impact**: 460 WoS publications have no citation data in this dashboard

### 4. External Author Affiliations Not Available
Data Pencapaian includes `EXTERNAL_AUTHORS` and `AFFILIATION` per publication. Expert Portal does not expose co-author institutional affiliations. The Scopus Abstract API (institutional tier) also does not return per-author affiliation in our current API key tier.
- **Impact**: Cannot build collaboration map; cannot verify institutional affiliation per paper
- **Possible future solution**: Scopus Author Search API + filter by UiTM AF-ID per paper (significant engineering effort)

### 5. Sambilan (Part-time) Staff Not Included
Data Pencapaian includes Sambilan staff who are not in Expert Portal. Their publications and grants contribute to faculty totals in official reports but are absent here.
- **Impact**: Faculty totals in this dashboard will be lower than Data Pencapaian totals

### 6. 158 Scopus Publications Without EID
Some staff pasted author profile URLs instead of article URLs when registering publications in Expert Portal. These have no extractable Scopus article ID, so citation count, quartile, and corresponding author cannot be fetched.

### 7. Corresponding Author Coverage Partial
- Scopus papers: 1,464 of 2,573 (57%) — 158 have no EID (see #6), rest were scraped successfully
- WoS papers: 283 of 447 (63%) — scraper was not completed; re-running will improve coverage
- Corresponding author scraping requires browser login and cannot be fully automated

### 8. Data Pencapaian Not Integrated
Data Pencapaian is a closed system (PRIME + IRES) accessible only to administrators. Data is distributed monthly as Excel files. Without API access, this dashboard cannot pull PRIME data directly. Any Data Pencapaian figures used here would need to be manually uploaded.

---

## Maintenance Schedule

| Task | Frequency | Method |
|---|---|---|
| Scrape Expert Portal | Weekly | Automatic (GitHub Actions) |
| Scopus API enrichment | Weekly | Automatic (GitHub Actions) |
| Corresponding author scrape | As needed | Manual — run locally with login |
| Data Pencapaian cross-check | Monthly | Manual — compare with admin-provided Excel |
