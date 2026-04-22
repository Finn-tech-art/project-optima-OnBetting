from __future__ import annotations
import asyncio
import random
from typing import Optional
from playwright.async_api import async_playwright, Browser, BrowserContext, Page, Route
from loguru import logger
from config.settings import settings
from core.resource_monitor import monitor

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]

BLOCKED_RESOURCE_TYPES = {"image", "stylesheet", "font", "media", "websocket", "other"}


class BrowserManager:
    """
    Singleton Playwright browser. Manages a pool of contexts up to
    `monitor.current_concurrency`. Automatically blocks heavy assets.
    """

    def __init__(self) -> None:
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lock:
            if self._browser is None:
                self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-extensions",
                        "--disable-background-networking",
                        "--single-process",
                        "--memory-pressure-off",
                    ],
                )
                logger.info("Browser started")

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        logger.info("Browser stopped")

    async def new_context(self) -> BrowserContext:
        if self._browser is None:
            await self.start()
        ctx = await self._browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={"width": 1280, "height": 720},
            locale="en-GB",
            timezone_id="Africa/Nairobi",
            java_script_enabled=True,
        )
        return ctx

    async def intercept_route(self, route: Route) -> None:
        """Abort non-data requests to save RAM."""
        if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
            await route.abort()
        else:
            await route.continue_()

    async def fetch_json_from_xhr(
        self,
        url: str,
        xhr_pattern: str,
        timeout: int = 20_000,
    ) -> Optional[dict]:
        """
        Navigate to `url` and intercept the first XHR response matching
        `xhr_pattern`. Returns the parsed JSON or None on failure.
        """
        monitor.check()
        ctx = await self.new_context()
        try:
            page: Page = await ctx.new_page()
            await page.route("**/*", self.intercept_route)

            captured = {}

            async def on_response(response):
                if xhr_pattern in response.url and not captured:
                    try:
                        captured["data"] = await response.json()
                    except Exception:
                        pass

            page.on("response", on_response)
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout)

            # Wait a moment for XHR to fire
            await page.wait_for_timeout(random.randint(1500, 3000))

            return captured.get("data")

        except Exception as e:
            logger.error(f"fetch_json_from_xhr failed for {url}: {e}")
            return None
        finally:
            await ctx.close()

    async def fetch_page_text(self, url: str, timeout: int = 20_000) -> Optional[str]:
        """Fetch page HTML (for scraping when no XHR available)."""
        monitor.check()
        ctx = await self.new_context()
        try:
            page: Page = await ctx.new_page()
            await page.route("**/*", self.intercept_route)
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            await page.wait_for_timeout(random.randint(800, 1800))
            return await page.content()
        except Exception as e:
            logger.error(f"fetch_page_text failed for {url}: {e}")
            return None
        finally:
            await ctx.close()


# Singleton
browser_manager = BrowserManager()
