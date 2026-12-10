"""Text volume check for the v4 diet: counts visible characters in the hero and on the page."""
import asyncio
import os
from playwright.async_api import async_playwright

BASE = os.environ.get("PP_BASE", "http://127.0.0.1:8000")


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        page = await b.new_page(viewport={"width": 1440, "height": 900})
        await page.goto(BASE, wait_until="networkidle")
        await page.wait_for_selector(".sample", timeout=20000)
        await page.wait_for_timeout(500)
        hero = await page.evaluate("""() => {
            const s = document.querySelector('.hero');
            return s ? s.innerText.replace(/\\s+/g, ' ').trim() : '';
        }""")
        page_text = await page.evaluate("document.body.innerText.replace(/\\s+/g, ' ').trim()")
        print({"hero_chars": len(hero), "hero_words": len(hero.split()), "page_chars": len(page_text)})
        await b.close()


asyncio.run(main())
