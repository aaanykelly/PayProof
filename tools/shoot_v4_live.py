"""Live checks and the v4 screenshots taken from the deployed site."""
import asyncio
import os
from playwright.async_api import async_playwright

BASE = os.environ.get("PP_BASE", "https://payproof-rose.vercel.app")
OUT = os.environ.get("PP_OUT", "docs/screenshots")
errors = []


async def main():
    os.makedirs(OUT, exist_ok=True)
    rep = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        page = await b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        await page.goto(BASE, wait_until="networkidle")
        await page.wait_for_selector(".sample", timeout=40000)
        await page.wait_for_timeout(1200)
        await page.screenshot(path=f"{OUT}/v4-hero.png")
        rep["hero"] = {
            "url": page.url,
            "h1": await page.inner_text("h1"),
            "samples": await page.locator(".sample").count(),
            "overflow": await page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
        }

        await page.get_by_text("Missing holiday & premium pay (KR)").click()
        await page.wait_for_selector("#read-card:not([hidden])", timeout=90000)
        await page.wait_for_timeout(1200)
        await page.locator("#read-card").scroll_into_view_if_needed()
        await page.wait_for_timeout(400)
        await page.screenshot(path=f"{OUT}/v4-step2.png")
        rep["step2"] = {"badge": await page.inner_text("#verify-badge"),
                        "rows": await page.locator("#field-table tbody tr").count()}

        await page.click("#confirm-btn")
        await page.wait_for_selector("#result-card:not([hidden])", timeout=90000)
        await page.wait_for_selector("#findings .finding", timeout=40000)
        await page.wait_for_timeout(1500)
        await page.locator("#result-card").scroll_into_view_if_needed()
        await page.wait_for_timeout(400)
        await page.screenshot(path=f"{OUT}/v4-result.png")
        rep["result"] = {
            "lead": await page.inner_text("#result-lead"),
            "totals": [await page.inner_text(x) for x in ("#stat-paid", "#stat-due", "#stat-gap")],
            "findings": await page.locator("#findings .finding").count(),
            "letter": await page.locator("#letter-card").is_visible(),
        }

        m = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        m.on("pageerror", lambda e: errors.append(f"mobile pageerror: {e}"))
        await m.goto(BASE, wait_until="networkidle")
        await m.wait_for_selector(".sample", timeout=40000)
        await m.wait_for_timeout(1000)
        await m.screenshot(path=f"{OUT}/v4-mobile.png")
        rep["mobile"] = {"overflow": await m.evaluate("document.documentElement.scrollWidth > window.innerWidth")}

        await b.close()
    rep["errors"] = errors
    print(rep)


asyncio.run(main())
