"""
Scrape corresponding author info from Scopus article pages.
Uses Playwright with a visible browser so the user can log in once.

Usage:
    python scripts/scrape_scopus_authors.py

Output:
    data/scopus_author_roles.json  — {eid: {authors: [...], corresponding_email: str}}
"""
import json, re, asyncio, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

# ── paths ──────────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent.parent
PUBS_FILE  = ROOT / "docs" / "data" / "expert_pubs.json"
OUT_FILE   = ROOT / "data" / "scopus_author_roles.json"

SCOPUS_LOGIN = "https://www.scopus.com"
ARTICLE_URL  = "https://www.scopus.com/record/display.uri?eid={eid}"

CONCURRENCY  = 3   # parallel pages (keep low to avoid rate limiting)
DELAY_MS     = 800  # ms between page loads per worker
TIMEOUT_MS   = 20_000


def collect_eids() -> dict:
    """Return {eid: [{"slug":..., "ref":..., "title":...}]} from expert_pubs.json"""
    pubs = json.loads(PUBS_FILE.read_text(encoding="utf-8"))
    scopus = [p for p in pubs if "SCOPUS" in p.get("index_name", "").upper()]
    eids: dict = {}
    for p in scopus:
        u = p.get("url", "")
        eid = None
        m = re.search(r"(2-s2\.0-\d+)", u)
        if m:
            eid = m.group(1)
        elif "publications/" in u:
            m2 = re.search(r"publications/(\d+)", u)
            if m2:
                eid = f"2-s2.0-{m2.group(1)}"
        if eid:
            eids.setdefault(eid, []).append({
                "slug": p["slug"], "ref": p.get("ref", ""), "title": p["title"]
            })
    return eids


EXTRACT_JS = """
() => {
    const result = {authors: [], corresponding_email: null};
    // Author list items
    const items = document.querySelectorAll('article li');
    let seq = 0;
    for (const li of items) {
        const btn = li.querySelector('button');
        if (!btn) continue;
        const name = btn.textContent.trim();
        // Skip non-author items (Abstract, Keywords, etc.)
        if (!name || name.length > 80 || /^(Abstract|Author keywords|Funding|Keyword|Corresponding|Subject|Document|View)/.test(name)) continue;
        seq++;
        const mailEl = li.querySelector('a[href^="mailto:"]');
        const email = mailEl ? mailEl.getAttribute('href').replace('mailto:', '') : null;
        result.authors.push({seq, name, email});
        if (email && !result.corresponding_email) result.corresponding_email = email;
    }
    return result;
}
"""


async def scrape_one(page, eid: str) -> dict | None:
    url = ARTICLE_URL.format(eid=eid)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
        # Wait for author list to appear
        await page.wait_for_selector("article li button", timeout=TIMEOUT_MS)
        data = await page.evaluate(EXTRACT_JS)
        return data
    except Exception as e:
        return {"error": str(e)[:120]}


async def worker(context, queue: asyncio.Queue, results: dict, done_count: list, total: int):
    page = await context.new_page()
    while True:
        try:
            eid = queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        data = await scrape_one(page, eid)
        results[eid] = data
        done_count[0] += 1
        if done_count[0] % 10 == 0 or done_count[0] == total:
            pct = done_count[0] * 100 // total
            status = "ok" if data and not data.get("error") else "err"
            print(f"  [{pct:3d}%] {done_count[0]}/{total}  {eid}  ({status})", flush=True)
            # Save checkpoint
            OUT_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        await asyncio.sleep(DELAY_MS / 1000)
    await page.close()


async def main():
    # Load already-done results (resume support)
    if OUT_FILE.exists():
        existing = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        print(f"Resuming: {len(existing)} EIDs already done")
    else:
        existing = {}

    eids = collect_eids()
    todo = [e for e in eids if e not in existing]
    total = len(todo)
    print(f"EIDs to scrape: {total}  (total unique: {len(eids)})")
    if not todo:
        print("Nothing to do.")
        return

    results = dict(existing)
    queue: asyncio.Queue = asyncio.Queue()
    for eid in todo:
        queue.put_nowait(eid)
    done_count = [0]

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)  # visible so user can log in
        context = await browser.new_context()

        # Open login page and wait for user to sign in
        login_page = await context.new_page()
        await login_page.goto(SCOPUS_LOGIN)
        print("\n" + "="*60)
        print("Please log into Scopus in the browser window that just opened.")
        print("Once logged in, press ENTER here to start scraping.")
        print("="*60)
        input()
        await login_page.close()

        # Launch concurrent workers
        t0 = time.time()
        workers = [
            asyncio.create_task(worker(context, queue, results, done_count, total))
            for _ in range(min(CONCURRENCY, total))
        ]
        await asyncio.gather(*workers)
        elapsed = time.time() - t0

        await browser.close()

    OUT_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    ok   = sum(1 for v in results.values() if v and not v.get("error") and v.get("authors"))
    err  = sum(1 for v in results.values() if v and v.get("error"))
    empty= sum(1 for v in results.values() if v and not v.get("authors") and not v.get("error"))
    print(f"\nDone in {elapsed/60:.1f} min — {ok} ok, {err} errors, {empty} empty")
    print(f"Saved to {OUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
