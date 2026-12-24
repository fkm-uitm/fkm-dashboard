"""
Scrape corresponding author info and JCR quartile from Web of Science article pages.
Uses Playwright with a visible browser so the user can log in once.

Usage:
    python scripts/scrape_wos_authors.py

Output:
    data/wos_author_roles.json  — {wos_id: {
        corresponding_email: str | null,
        corresponding_name:  str | null,
        authors:             [{seq, name}],
        jcr_quartile:        "Q1" | "Q2" | "Q3" | "Q4" | null,
        jcr_category:        str | null,   # e.g. "Materials Science, Multidisciplinary"
        times_cited:         int | null,   # WoS Core Collection citation count
    }}

Note on JCR quartile:
    Extracted from the "Journal Citation Reports" section on the WoS full-record page
    (visible only when logged in with institutional access).
    This is the JIF-based quartile used by Data Pencapaian — different from CiteScore quartile.
"""
import json, re, asyncio, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

ROOT      = Path(__file__).parent.parent
PUBS_FILE = ROOT / "docs" / "data" / "expert_pubs.json"
OUT_FILE  = ROOT / "data" / "wos_author_roles.json"

WOS_LOGIN   = "https://www.webofscience.com"
ARTICLE_URL = "https://www.webofscience.com/wos/woscc/full-record/{wos_id}"

CONCURRENCY = 3
DELAY_MS    = 800
TIMEOUT_MS  = 20_000


def collect_wos_ids() -> dict:
    pubs = json.loads(PUBS_FILE.read_text(encoding="utf-8"))
    wos_ids: dict = {}
    for p in pubs:
        if p.get("index_name") != "WEB OF SCIENCE":
            continue
        u = (p.get("url") or "").replace("\n", "").strip()
        m = re.search(r"(WOS:[A-Z0-9]+)", u)
        if m:
            wid = m.group(1)
            wos_ids.setdefault(wid, []).append({
                "slug": p["slug"], "ref": p.get("ref", ""), "title": p["title"]
            })
    return wos_ids


EXTRACT_JS = """
() => {
    const result = {
        corresponding_email: null,
        corresponding_name:  null,
        authors:             [],
        jcr_quartile:        null,
        jcr_category:        null,
        times_cited:         null,
    };

    // ── Corresponding author email ────────────────────────────────────
    const mailEl = document.querySelector('a[href^="mailto:"]');
    if (mailEl) result.corresponding_email = mailEl.getAttribute('href').replace('mailto:','');

    // ── Corresponding author name ─────────────────────────────────────
    document.querySelectorAll('*').forEach(el => {
        if (el.children.length === 0 && el.textContent.includes('(corresponding author)')) {
            const name = el.textContent.replace('(corresponding author)', '').trim();
            if (name && name.length < 80 && !result.corresponding_name) {
                result.corresponding_name = name;
            }
        }
    });

    // ── Author list ───────────────────────────────────────────────────
    const authorEls = document.querySelectorAll('[data-ta="author-name"], .author-link, [class*="author-name"]');
    authorEls.forEach((el, i) => {
        const name = el.textContent.trim();
        if (name && name.length < 80) result.authors.push({seq: i+1, name});
    });

    // ── JCR Quartile ──────────────────────────────────────────────────
    // WoS full-record page shows JCR ranking in several possible locations.
    // Strategy: search all text nodes for "Q1"/"Q2"/"Q3"/"Q4" near "Journal Citation Reports".

    // 1. Look for a dedicated JCR section heading, then find Q-label nearby
    const allText = document.body.innerText || '';

    // Pattern: "Q1 in <category>" or "Quartile: Q2" anywhere in the page text
    const qMatch = allText.match(/\\b(Q[1-4])\\s+in\\s+([^\\n\\r]{3,80})/i);
    if (qMatch) {
        result.jcr_quartile = qMatch[1].toUpperCase();
        result.jcr_category = qMatch[2].trim().replace(/\\s+/g, ' ');
    }

    // 2. Fallback: look for elements that explicitly mention JCR rank
    if (!result.jcr_quartile) {
        // WoS sometimes uses aria labels or data attributes
        const jcrEls = document.querySelectorAll(
            '[class*="jcr"], [class*="quartile"], [data-ta*="jcr"], [data-ta*="quartile"], [id*="jcr"]'
        );
        for (const el of jcrEls) {
            const txt = el.textContent.trim();
            const m = txt.match(/\\b(Q[1-4])\\b/i);
            if (m) {
                result.jcr_quartile = m[1].toUpperCase();
                // Try to extract category from same element
                const cat = txt.replace(/Q[1-4]/i, '').replace(/quartile|ranking|jcr|in|:/gi, '').trim();
                if (cat.length > 2 && cat.length < 100) result.jcr_category = cat;
                break;
            }
        }
    }

    // 3. Fallback: scan all spans/divs near "Journal Citation Reports" text
    if (!result.jcr_quartile) {
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walker.nextNode())) {
            if (node.textContent.includes('Journal Citation Reports')) {
                // Check parent and siblings
                const parent = node.parentElement;
                const section = parent ? (parent.closest('section,article,div[class]') || parent) : null;
                if (section) {
                    const secText = section.innerText || section.textContent || '';
                    const m = secText.match(/\\b(Q[1-4])\\b/i);
                    if (m) {
                        result.jcr_quartile = m[1].toUpperCase();
                        const catM = secText.match(/Q[1-4]\\s+in\\s+([^\\n]{3,80})/i);
                        if (catM) result.jcr_category = catM[1].trim();
                        break;
                    }
                }
            }
        }
    }

    // ── Times Cited ───────────────────────────────────────────────────
    // WoS article page shows "Times Cited: 42" or a clickable count element.

    // 1. Dedicated times-cited element (data attribute or class)
    const citedEl = document.querySelector(
        '[data-ta="times-cited-count"], [class*="times-cited"], [class*="timesCited"], [id*="times-cited"]'
    );
    if (citedEl) {
        const n = parseInt(citedEl.textContent.trim().replace(/,/g, ''), 10);
        if (!isNaN(n)) result.times_cited = n;
    }

    // 2. Fallback: "Times Cited: <number>" pattern in page text
    if (result.times_cited === null) {
        const tcMatch = allText.match(/Times\\s+Cited[:\\s]+([\\d,]+)/i);
        if (tcMatch) {
            const n = parseInt(tcMatch[1].replace(/,/g, ''), 10);
            if (!isNaN(n)) result.times_cited = n;
        }
    }

    // 3. Fallback: look for a prominent citation count near "Web of Science Core Collection"
    if (result.times_cited === null) {
        const links = document.querySelectorAll('a[href*="citing-articles"], a[href*="times-cited"]');
        for (const a of links) {
            const n = parseInt(a.textContent.trim().replace(/,/g, ''), 10);
            if (!isNaN(n) && n >= 0) { result.times_cited = n; break; }
        }
    }

    return result;
}
"""


async def scrape_one(page, wos_id: str) -> dict | None:
    url = ARTICLE_URL.format(wos_id=wos_id)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
        # Wait for author content; JCR section may load slightly later
        await page.wait_for_selector('a[href^="mailto:"], [class*="author"]', timeout=TIMEOUT_MS)
        # Extra wait to let JCR section render (it's often in a lazy-loaded panel)
        await asyncio.sleep(1.5)
        data = await page.evaluate(EXTRACT_JS)
        return data
    except Exception as e:
        return {"error": str(e)[:120]}


async def worker(context, queue: asyncio.Queue, results: dict, done_count: list, total: int):
    page = await context.new_page()
    while True:
        try:
            wos_id = queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        data = await scrape_one(page, wos_id)
        results[wos_id] = data
        done_count[0] += 1
        if done_count[0] % 10 == 0 or done_count[0] == total:
            pct = done_count[0] * 100 // total
            if data and not data.get("error"):
                q = data.get("jcr_quartile") or "-"
                c = data.get("times_cited")
                c_str = str(c) if c is not None else "-"
                status = f"ok  JCR:{q}  cited:{c_str}"
            else:
                status = "err"
            print(f"  [{pct:3d}%] {done_count[0]}/{total}  {wos_id}  ({status})", flush=True)
            OUT_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        await asyncio.sleep(DELAY_MS / 1000)
    await page.close()


NEW_FIELDS = ("jcr_quartile", "times_cited")

def _needs_rescrape(entry: dict) -> bool:
    """True if entry is missing any new fields (error entries always retry)."""
    if not entry or entry.get("error"):
        return True
    return any(f not in entry for f in NEW_FIELDS)


async def main():
    if OUT_FILE.exists():
        existing = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        stale = sum(1 for v in existing.values() if _needs_rescrape(v))
        print(f"Cache: {len(existing)} entries  ({stale} missing new fields — will re-scrape)")
    else:
        existing = {}

    wos_ids = collect_wos_ids()
    # Include: never scraped OR missing new fields
    todo = [w for w in wos_ids if w not in existing or _needs_rescrape(existing[w])]
    total = len(todo)
    print(f"WoS IDs to scrape: {total}  (total unique: {len(wos_ids)})")
    if not todo:
        print("Nothing to do.")
        return

    results = dict(existing)
    queue: asyncio.Queue = asyncio.Queue()
    for wid in todo:
        queue.put_nowait(wid)
    done_count = [0]

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()

        login_page = await context.new_page()
        await login_page.goto(WOS_LOGIN)
        print("\n" + "="*60)
        print("Please log into Web of Science in the browser window.")
        print("Once logged in, press ENTER here to start scraping.")
        print("="*60)
        input()
        await login_page.close()

        t0 = time.time()
        workers = [
            asyncio.create_task(worker(context, queue, results, done_count, total))
            for _ in range(min(CONCURRENCY, total))
        ]
        await asyncio.gather(*workers)
        elapsed = time.time() - t0

        await browser.close()

    OUT_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    ok       = sum(1 for v in results.values() if v and not v.get("error"))
    err      = sum(1 for v in results.values() if v and v.get("error"))
    with_q   = sum(1 for v in results.values() if v and v.get("jcr_quartile"))
    with_cit = sum(1 for v in results.values() if v and v.get("times_cited") is not None)
    with_cor = sum(1 for v in results.values() if v and v.get("corresponding_email"))
    pct = lambda n: f"{n*100//ok if ok else 0}%"
    print(f"\nDone in {elapsed/60:.1f} min — {ok} ok, {err} errors")
    print(f"  JCR quartile found : {with_q}/{ok} ({pct(with_q)})")
    print(f"  Times cited found  : {with_cit}/{ok} ({pct(with_cit)})")
    print(f"  Corresponding email: {with_cor}/{ok} ({pct(with_cor)})")
    print(f"Saved to {OUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
