"""
Scrape corresponding author info from Web of Science article pages.
Uses Playwright with a visible browser so the user can log in once.

Usage:
    python scripts/scrape_wos_authors.py

Output:
    data/wos_author_roles.json  — {wos_id: {corresponding_email: str, corresponding_name: str}}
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
    const result = {corresponding_email: null, corresponding_name: null, authors: []};

    // Email from mailto link
    const mailEl = document.querySelector('a[href^="mailto:"]');
    if (mailEl) result.corresponding_email = mailEl.getAttribute('href').replace('mailto:','');

    // Corresponding author name — marked with "(corresponding author)" text
    document.querySelectorAll('*').forEach(el => {
        if (el.children.length === 0 && el.textContent.includes('(corresponding author)')) {
            const name = el.textContent.replace('(corresponding author)', '').trim();
            if (name && name.length < 80 && !result.corresponding_name) {
                result.corresponding_name = name;
            }
        }
    });

    // Author list (ordered, comma-separated in header area)
    const authorEls = document.querySelectorAll('[data-ta="author-name"], .author-link, [class*="author-name"]');
    authorEls.forEach((el, i) => {
        const name = el.textContent.trim();
        if (name && name.length < 80) result.authors.push({seq: i+1, name});
    });

    return result;
}
"""


async def scrape_one(page, wos_id: str) -> dict | None:
    url = ARTICLE_URL.format(wos_id=wos_id)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
        # Wait for article content to load
        await page.wait_for_selector('a[href^="mailto:"], [class*="author"]', timeout=TIMEOUT_MS)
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
            status = "ok" if data and not data.get("error") else "err"
            print(f"  [{pct:3d}%] {done_count[0]}/{total}  {wos_id}  ({status})", flush=True)
            OUT_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        await asyncio.sleep(DELAY_MS / 1000)
    await page.close()


async def main():
    if OUT_FILE.exists():
        existing = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        print(f"Resuming: {len(existing)} WoS IDs already done")
    else:
        existing = {}

    wos_ids = collect_wos_ids()
    todo = [w for w in wos_ids if w not in existing]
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
    ok    = sum(1 for v in results.values() if v and not v.get("error"))
    err   = sum(1 for v in results.values() if v and v.get("error"))
    print(f"\nDone in {elapsed/60:.1f} min — {ok} ok, {err} errors")
    print(f"Saved to {OUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
