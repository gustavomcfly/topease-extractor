import asyncio
import random
import sys
from playwright.async_api import async_playwright


async def _scrape_pages(
    cdp_url: str,
    url_keyword: str,
    max_pages: int,
    min_delay: float,
    max_delay: float,
    scroll_step_ratio: float = 0.7,
    scroll_wait: float = 0.25,
    progress_callback=None,
):
    all_rows = []
    headers = []
    error_msg = None

    async with async_playwright() as p:
        # Attach to your already-open Chrome instance
        browser = await p.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0]

        # Find the open Topease tab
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
                # Wait up to 30 seconds for table rows to be present
                await target_page.wait_for_selector("table tbody tr", timeout=30000)

                # Extract headers once on the first page
                if not headers:
                    raw_headers = await target_page.locator("table thead th").all_inner_texts()
                    headers = [h.strip() for h in raw_headers if h.strip()]

                # Find the scrollable container around the table and reset it to the top
                scroll_container = await target_page.evaluate_handle("""() => {
                    const row = document.querySelector('table tbody tr');
                    let el = row ? row.parentElement : null;
                    while (el && el !== document.body) {
                        const style = window.getComputedStyle(el);
                        if (el.scrollHeight > el.clientHeight && /(auto|scroll)/.test(style.overflowY)) {
                            return el;
                        }
                        el = el.parentElement;
                    }
                    return document.scrollingElement || document.documentElement;
                }""")

                await scroll_container.evaluate("el => el.scrollTop = 0")
                await asyncio.sleep(scroll_wait)

                # Scroll through the virtual table and collect all rows on this page
                page_seen = set()
                while True:
                    rows_locator = target_page.locator("table tbody tr")
                    row_count = await rows_locator.count()

                    for i in range(row_count):
                        cells = await rows_locator.nth(i).locator("td").all_inner_texts()
                        cleaned = [c.replace("\n", " ").strip() for c in cells]
                        row_key = tuple(cleaned)
                        if any(cleaned) and row_key not in page_seen:
                            page_seen.add(row_key)
                            all_rows.append(cleaned)

                    # Scroll down by the configured percentage of the visible table height
                    at_bottom = await scroll_container.evaluate(
                        """(el, ratio) => {
                            const prev = el.scrollTop;
                            el.scrollTop += Math.max(el.clientHeight * ratio, 150);
                            return el.scrollTop === prev || (el.scrollTop + el.clientHeight >= el.scrollHeight - 2);
                        }""",
                        scroll_step_ratio,
                    )

                    if at_bottom:
                        break

                    await asyncio.sleep(scroll_wait)

                if progress_callback:
                    progress_callback(current_page, max_pages, len(all_rows))

                # Stop if we reached the requested page limit
                if current_page >= max_pages:
                    break

                # Click the "Next" (>) pagination button (Ant Design / Element UI standard selectors)
                next_btn = target_page.locator(
                    "button.btn-next:not([disabled]), li.ant-pagination-next:not(.ant-pagination-disabled) button"
                ).first

                if await next_btn.count() == 0:
                    break

                await next_btn.click()

                # Human-like random pause before reading the next page
                await asyncio.sleep(random.uniform(min_delay, max_delay))

        except Exception as e:
            # Capture the error instead of crashing so partial data is still returned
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
                progress_callback,
            )
        )
    finally:
        loop.close()