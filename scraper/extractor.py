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
    progress_callback=None,
):
    all_rows = []
    headers = []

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

        for current_page in range(1, max_pages + 1):
            # Wait for table rows to be present
            await target_page.wait_for_selector("table tbody tr", timeout=15000)

            # Extract headers once on the first page
            if not headers:
                raw_headers = await target_page.locator("table thead th").all_inner_texts()
                headers = [h.strip() for h in raw_headers if h.strip()]

            # Extract all visible rows on the current page
            rows_locator = target_page.locator("table tbody tr")
            row_count = await rows_locator.count()

            for i in range(row_count):
                cells = await rows_locator.nth(i).locator("td").all_inner_texts()
                cleaned = [c.replace("\n", " ").strip() for c in cells]
                if any(cleaned):
                    all_rows.append(cleaned)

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

    return headers, all_rows


def run_extraction(
    cdp_url: str = "http://localhost:9222",
    url_keyword: str = "topease",
    max_pages: int = 3,
    min_delay: float = 2.5,
    max_delay: float = 5.0,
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
            _scrape_pages(cdp_url, url_keyword, max_pages, min_delay, max_delay, progress_callback)
        )
    finally:
        loop.close()