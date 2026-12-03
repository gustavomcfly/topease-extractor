import asyncio
import csv
import os
import random
import sys
from playwright.async_api import async_playwright


_GET_TABLE_ROWS_JS = """() => {
    const dateRegex = /^\\d{4}-\\d{2}-\\d{2}$/;
    const tables = Array.from(document.querySelectorAll('table'));
    let targetTable = null;

    for (const tbl of tables) {
        const cells = Array.from(tbl.querySelectorAll('tbody tr td'));
        if (cells.some(td => dateRegex.test(td.innerText.trim()))) {
            targetTable = tbl;
            break;
        }
    }
    if (!targetTable) return [];

    return Array.from(targetTable.querySelectorAll('tbody tr')).map(tr => {
        const key = tr.getAttribute('data-row-key')
            || tr.getAttribute('row-id')
            || tr.getAttribute('aria-rowindex')
            || tr.id
            || '';
        const cells = Array.from(tr.querySelectorAll('td')).map(
            td => td.innerText.replace(/\\n/g, ' ').trim()
        );
        return { key, cells };
    });
}"""

_GET_SCROLL_CONTAINER_JS = """() => {
    const dateRegex = /^\\d{4}-\\d{2}-\\d{2}$/;
    const tables = Array.from(document.querySelectorAll('table'));
    let targetTable = null;

    for (const tbl of tables) {
        const cells = Array.from(tbl.querySelectorAll('tbody tr td'));
        if (cells.some(td => dateRegex.test(td.innerText.trim()))) {
            targetTable = tbl;
            break;
        }
    }

    let el = targetTable ? targetTable.parentElement : null;
    while (el && el !== document.body) {
        const style = window.getComputedStyle(el);
        if (el.scrollHeight > el.clientHeight && /(auto|scroll)/.test(style.overflowY)) {
            return el;
        }
        el = el.parentElement;
    }
    return document.scrollingElement || document.documentElement;
}"""


async def _wait_for_page_change(target_page, previous_first_sig, timeout_sec: float = 30.0):
    """Wait until the table's top row changes after clicking Next."""
    deadline = asyncio.get_event_loop().time() + timeout_sec
    while asyncio.get_event_loop().time() < deadline:
        rows = await target_page.evaluate(_GET_TABLE_ROWS_JS)
        if rows:
            first_sig = (rows[0]["key"], tuple(rows[0]["cells"]))
            if first_sig != previous_first_sig:
                return True
        await asyncio.sleep(0.4)
    return False


async def _scrape_pages(
    cdp_url: str,
    url_keyword: str,
    max_pages: int,
    min_delay: float,
    max_delay: float,
    scroll_step_ratio: float = 0.7,
    scroll_wait: float = 0.25,
    checkpoint_path: str | None = None,
    progress_callback=None,
):
    all_rows = []
    headers = []
    error_msg = None

    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]

        target_page = None
        for page in context.pages:
            if url_keyword.lower() in page.url.lower():
                target_page = page
                break

        if not target_page:
            raise RuntimeError(
                f"No open tab found containing '{url_keyword}'. "
                "Make sure Topease is open in the debug Chrome window."
            )

        try:
            for current_page in range(1, max_pages + 1):
                await target_page.wait_for_selector("table tbody tr", timeout=30000)

                if not headers:
                    raw_headers = await target_page.locator("table thead th").all_inner_texts()
                    headers = [h.strip() for h in raw_headers if h.strip()]

                scroll_container = await target_page.evaluate_handle(_GET_SCROLL_CONTAINER_JS)

                # Reset scroll to the top of the table
                await scroll_container.evaluate("el => el.scrollTop = 0")
                await asyncio.sleep(scroll_wait)

                # Capture the top row signature so we can verify the Next click loads new data
                top_rows = await target_page.evaluate(_GET_TABLE_ROWS_JS)
                first_row_sig = (
                    (top_rows[0]["key"], tuple(top_rows[0]["cells"])) if top_rows else None
                )

                page_seen = set()
                while True:
                    visible_rows = await target_page.evaluate(_GET_TABLE_ROWS_JS)

                    for item in visible_rows:
                        cleaned = item["cells"]
                        if not any(cleaned):
                            continue
                        # Use DOM row key if available; otherwise fall back to row text
                        row_id = item["key"] if item["key"] else tuple(cleaned)
                        if row_id not in page_seen:
                            page_seen.add(row_id)
                            all_rows.append(cleaned)

                    # Scroll down; only stop when scrollTop could NOT advance
                    # (meaning we already read the very bottom on this iteration)
                    could_not_scroll = await scroll_container.evaluate(
                        """(el, ratio) => {
                            const prev = el.scrollTop;
                            el.scrollTop += Math.max(el.clientHeight * ratio, 150);
                            return Math.abs(el.scrollTop - prev) < 1;
                        }""",
                        scroll_step_ratio,
                    )

                    if could_not_scroll:
                        break

                    await asyncio.sleep(scroll_wait)

                # Auto-save progress to disk after every page
                if checkpoint_path and all_rows:
                    folder = os.path.dirname(checkpoint_path)
                    if folder:
                        os.makedirs(folder, exist_ok=True)
                    tmp_path = f"{checkpoint_path}.tmp"
                    with open(tmp_path, "w", newline="", encoding="utf-8-sig") as f:
                        writer = csv.writer(f, delimiter=";")
                        if headers:
                            writer.writerow(headers)
                        writer.writerows(all_rows)
                    os.replace(tmp_path, checkpoint_path)

                if progress_callback:
                    progress_callback(current_page, max_pages, len(all_rows))

                if current_page >= max_pages:
                    break

                next_btn = target_page.locator(
                    "button.btn-next:not([disabled]), li.ant-pagination-next:not(.ant-pagination-disabled) button"
                ).first

                if await next_btn.count() == 0:
                    break

                await next_btn.click()

                # Wait for the new page's rows to actually replace the old ones
                if first_row_sig is not None:
                    changed = await _wait_for_page_change(target_page, first_row_sig, timeout_sec=30.0)
                    if not changed:
                        error_msg = f"Page {current_page + 1} did not finish loading within 30s."
                        break

                # Human-like random pause before scrolling the next page
                await asyncio.sleep(random.uniform(min_delay, max_delay))

        except Exception as e:
            error_msg = f"Stopped on page {current_page}: {e}"

    return {"headers": headers, "rows": all_rows, "error": error_msg}


def run_extraction(
    cdp_url: str = "http://localhost:9222",
    url_keyword: str = "topease",
    max_pages: int = 3,
    min_delay: float = 2.5,
    max_delay: float = 5.0,
    scroll_step_ratio: float = 0.7,
    scroll_wait: float = 0.25,
    checkpoint_path: str | None = None,
    progress_callback=None,
):
    """Sync wrapper that safely runs Playwright inside Streamlit on Windows."""
    if sys.platform == "win32":
        loop = asyncio.ProactorEventLoop()
    else:
        loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(
            _scrape_pages(
                cdp_url,
                url_keyword,
                max_pages,
                min_delay,
                max_delay,
                scroll_step_ratio,
                scroll_wait,
                checkpoint_path,
                progress_callback,
            )
        )
    finally:
        loop.close()