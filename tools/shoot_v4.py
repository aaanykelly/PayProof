"""Screenshots and checks for the PayProof v4 editorial redesign."""
import asyncio
import os
from playwright.async_api import async_playwright

BASE = os.environ.get("PP_BASE", "http://127.0.0.1:8000")
OUT = os.environ.get("PP_OUT", "/workspace/tmp/v4shots")
MANUAL = os.environ.get("PP_MANUAL") == "1"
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
        await page.wait_for_selector(".sample", timeout=20000)
        await page.wait_for_timeout(700)
        await page.screenshot(path=f"{OUT}/hero.png")
        rep["hero"] = {
            "h1": await page.inner_text("h1"),
            "samples": await page.locator(".sample").count(),
            "overflow": await page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
            "fonts": await page.evaluate("document.fonts.check('16px Newsreader')"),
            "hero_chars": await page.evaluate("document.querySelector('.hero').innerText.replace(/\\s+/g,' ').trim().length"),
            "page_chars": await page.evaluate("document.body.innerText.replace(/\\s+/g,' ').trim().length"),
        }

        await page.get_by_text("Missing holiday & premium pay (KR)").click()
        await page.wait_for_selector("#read-card:not([hidden])", timeout=40000)
        await page.wait_for_timeout(700)
        await page.locator("#read-card").scroll_into_view_if_needed()
        await page.screenshot(path=f"{OUT}/step2.png")
        rep["step2"] = {"badge": await page.inner_text("#verify-badge"),
                        "rows": await page.locator("#field-table tbody tr").count()}

        await page.click("#confirm-btn")
        await page.wait_for_selector("#result-card:not([hidden])", timeout=60000)
        await page.wait_for_selector("#findings .finding", timeout=30000)
        await page.wait_for_timeout(900)
        await page.locator("#result-card").scroll_into_view_if_needed()
        await page.screenshot(path=f"{OUT}/result.png")
        await page.screenshot(path=f"{OUT}/result-full.png", full_page=True)
        rep["result"] = {
            "lead": await page.inner_text("#result-lead"),
            "totals": [await page.inner_text(x) for x in ("#stat-paid", "#stat-due", "#stat-gap")],
            "findings": await page.locator("#findings .finding").count(),
            "letter": await page.locator("#letter-card").is_visible(),
        }
        await page.locator("#letter-card").scroll_into_view_if_needed()
        await page.screenshot(path=f"{OUT}/letter.png")

        # one details toggle open, to check the folded text
        await page.locator("#findings .finding").first.scroll_into_view_if_needed()
        await page.locator("#findings .finding").first.locator("summary").click()
        await page.wait_for_timeout(400)
        await page.screenshot(path=f"{OUT}/result-details.png")
        await page.locator("#findings .finding").first.locator("summary").click()

        await page.click('.role-card[data-role="employer"]')
        await page.wait_for_timeout(700)
        rep["employer"] = {"lead": await page.inner_text("#result-lead"),
                           "paidLabel": await page.inner_text("#stat-paid-label"),
                           "gapLabel": await page.inner_text("#stat-gap-label")}
        await page.locator("#result-card").scroll_into_view_if_needed()
        await page.screenshot(path=f"{OUT}/employer.png")
        await page.click('.role-card[data-role="worker"]')

        await page.click('a[href="#judges"]')
        await page.wait_for_timeout(1400)
        await page.locator("#judges-details").scroll_into_view_if_needed()
        await page.screenshot(path=f"{OUT}/judges.png")

        m = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        m.on("pageerror", lambda e: errors.append(f"mobile pageerror: {e}"))
        await m.goto(BASE, wait_until="networkidle")
        await m.wait_for_selector(".sample", timeout=20000)
        await m.wait_for_timeout(700)
        await m.screenshot(path=f"{OUT}/mobile-hero.png")
        rep["mobileHero"] = {"overflow": await m.evaluate("document.documentElement.scrollWidth > window.innerWidth")}
        await m.get_by_text("Missing holiday & premium pay (KR)").click()
        await m.wait_for_selector("#read-card:not([hidden])", timeout=40000)
        await m.wait_for_timeout(600)
        await m.locator("#read-card").scroll_into_view_if_needed()
        await m.screenshot(path=f"{OUT}/mobile-step2.png")
        await m.click("#confirm-btn")
        await m.wait_for_selector("#result-card:not([hidden])", timeout=60000)
        await m.wait_for_timeout(900)
        await m.locator("#result-card").scroll_into_view_if_needed()
        await m.screenshot(path=f"{OUT}/mobile-result.png")
        rep["mobileResult"] = {"overflow": await m.evaluate("document.documentElement.scrollWidth > window.innerWidth")}
        if not MANUAL:
            await m.screenshot(path=f"{OUT}/mobile-full.png", full_page=True)

        await b.close()
    rep["errors"] = errors
    print(rep)


asyncio.run(main())
