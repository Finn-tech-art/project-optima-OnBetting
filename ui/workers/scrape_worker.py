from __future__ import annotations
import asyncio
from PySide6.QtCore import QThread, Signal
from loguru import logger
from scraper.betika import get_betika_matches
from scraper.browser import browser_manager


class ScrapeWorker(QThread):
    """
    Runs the Betika scraper in a background thread.
    Emits matches_ready when done, or error on failure.
    """
    matches_ready = Signal(list)
    error = Signal(str)
    status = Signal(str)

    def run(self) -> None:
        self.status.emit("Connecting to Betika...")
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            # Pre-warm Playwright in this worker's event loop to avoid cross-loop races
            try:
                loop.run_until_complete(browser_manager.start())
            except Exception:
                # If warming fails, we'll still attempt the normal scrape which will start as needed
                logger.debug("Browser warm-up failed; proceeding to scrape which will start browser on demand")

            matches = loop.run_until_complete(get_betika_matches())
            loop.close()
            self.status.emit(f"Scraped {len(matches)} matches")
            self.matches_ready.emit(matches)
        except Exception as e:
            logger.error(f"ScrapeWorker error: {e}")
            self.error.emit(str(e))
