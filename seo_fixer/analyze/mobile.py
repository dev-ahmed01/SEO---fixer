"""Optional mobile/desktop parity checks, deliberately NOT Google's retired MFT."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

from seo_fixer.foundation.core import validate_target

TOKEN = re.compile(r"\w+", re.UNICODE)


def assess_mobile_snapshots(url: str, desktop: dict, mobile: dict) -> dict:
    a = set(TOKEN.findall((desktop.get("text") or "").casefold()))
    b = set(TOKEN.findall((mobile.get("text") or "").casefold()))
    parity = len(a & b) / len(a | b) if a | b else 1.0
    flags = []
    if desktop.get("status") and mobile.get("status") and desktop["status"] < 400 <= mobile["status"]:
        flags.append("mobile_http_error")
    dhost = urlsplit(desktop.get("final_url") or url).hostname
    mhost = urlsplit(mobile.get("final_url") or url).hostname
    if dhost != mhost or urlsplit(desktop.get("final_url") or url).path != urlsplit(mobile.get("final_url") or url).path:
        flags.append("mobile_redirect_mismatch")
    if len(a | b) >= 30 and parity < .60:
        flags.append("mobile_content_parity")
    if (mobile.get("scroll_width") or 0) > (mobile.get("viewport_width") or 390) + 15:
        flags.append("mobile_horizontal_overflow")
    if (mobile.get("small_targets") or 0) > 0:
        flags.append("small_touch_targets")
    if (mobile.get("small_text") or 0) > 0:
        flags.append("small_mobile_text")
    if (mobile.get("unsupported_media") or 0) > 0:
        flags.append("unsupported_mobile_media")
    penalties = {
        "mobile_http_error": 40, "mobile_redirect_mismatch": 25,
        "mobile_content_parity": 25, "mobile_horizontal_overflow": 15,
        "small_touch_targets": 10, "small_mobile_text": 10,
        "unsupported_mobile_media": 15,
    }
    score = max(0, 100 - sum(penalties.get(code, 0) for code in flags))
    return {
        "mobile_score": score,
        "score_method": "heuristic_penalties_not_google_score",
        "url": url, "desktop_status": desktop.get("status"),
        "mobile_status": mobile.get("status"),
        "desktop_final_url": desktop.get("final_url"),
        "mobile_final_url": mobile.get("final_url"),
        "parity_jaccard": round(parity, 3),
        "small_targets": mobile.get("small_targets", 0),
        "small_text": mobile.get("small_text", 0),
        "unsupported_media": mobile.get("unsupported_media", 0),
        "scroll_width": mobile.get("scroll_width"),
        "viewport_width": mobile.get("viewport_width"),
        "flags": flags, "method": "heuristic_browser_comparison_not_google_mft",
    }


async def check_mobile(
    urls: list[str], limit: int = 3, timeout: float = 20,
    allow_private: bool = False, delay: float = 1,
) -> list[dict]:
    if not 0 <= limit <= 20:
        raise ValueError("Mobile sample limit must be between 0 and 20")
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise ValueError("Install browser support with pip install 'seo-fixer[browser]'") from exc

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            results = []
            for url in list(dict.fromkeys(urls))[:limit]:
                validate_target(url, allow_private)
                try:
                    desktop = await _snapshot(browser, url, False, timeout, allow_private)
                    mobile = await _snapshot(browser, url, True, timeout, allow_private)
                    results.append(assess_mobile_snapshots(url, desktop, mobile))
                except Exception as exc:
                    # No browser error details can leak credentials or internal URLs.
                    results.append({"url": url, "error": "Browser comparison unavailable.",
                                    "flags": ["mobile_check_unavailable"]})
                if delay:
                    await asyncio.sleep(delay)
            return results
        finally:
            await browser.close()


async def _snapshot(browser, url: str, is_mobile: bool, timeout: float,
                    allow_private: bool) -> dict:
    ctx = await browser.new_context(
        viewport={"width": 390 if is_mobile else 1365, "height": 844 if is_mobile else 900},
        is_mobile=is_mobile, has_touch=is_mobile,
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
            if is_mobile else
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
        ),
    )
    page = await ctx.new_page()

    async def guard(route):
        try:
            await asyncio.to_thread(validate_target, route.request.url, allow_private)
            await route.continue_()
        except (ValueError, OSError):
            await route.abort()
    try:
        await page.route("**/*", guard)
        response = await page.goto(url, wait_until="domcontentloaded", timeout=int(timeout * 1000))
        await page.wait_for_timeout(400)
        values = await page.evaluate("""() => {
            const root = document.querySelector('main') || document.querySelector('article') || document.body;
            const text = root ? root.innerText.slice(0, 40000) : '';
            const visible = el => !!(el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
            const targets = [...document.querySelectorAll('a,button,input,select,textarea')].filter(visible);
            const smallTargets = targets.filter(el => { const r=el.getBoundingClientRect();
                return r.width < 24 || r.height < 24; }).length;
            const textNodes = [...document.querySelectorAll('p,li,span')].filter(visible);
            const smallText = textNodes.filter(el => parseFloat(getComputedStyle(el).fontSize) < 12).length;
            const unsupportedMedia = document.querySelectorAll(
                'object[type*="flash"],embed[type*="flash"],object[data$=".swf"],embed[src$=".swf"]'
            ).length;
            return {text, small_targets:smallTargets, small_text:smallText,
                unsupported_media:unsupportedMedia,
                scroll_width:document.documentElement.scrollWidth, viewport_width:innerWidth};
        }""")
        values["status"] = response.status if response else 0
        values["final_url"] = page.url
        return values
    finally:
        await ctx.close()
