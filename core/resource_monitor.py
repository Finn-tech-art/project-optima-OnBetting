from __future__ import annotations
import asyncio
import psutil
from loguru import logger
from config.settings import settings


class ResourceError(Exception):
    """Raised when RAM usage exceeds the halt threshold."""


class ResourceMonitor:
    """
    Monitors system RAM and signals the pipeline to slow down or halt.
    Runs as a background asyncio task alongside the pipeline.
    """

    def __init__(self) -> None:
        self.halt_event = asyncio.Event()
        self.current_ram_pct: float = 0.0
        self.current_concurrency: int = settings.max_concurrent_scrapers

    async def monitor_loop(self, interval_seconds: float = 5.0) -> None:
        """Background coroutine. Run with asyncio.create_task()."""
        while True:
            mem = psutil.virtual_memory()
            self.current_ram_pct = mem.percent / 100.0

            used_gb = mem.used / 1e9
            total_gb = mem.total / 1e9

            if self.current_ram_pct >= settings.ram_halt_threshold:
                if not self.halt_event.is_set():
                    logger.critical(
                        f"RAM HALT — {mem.percent:.0f}% used "
                        f"({used_gb:.1f}GB / {total_gb:.1f}GB). "
                        f"Pipeline suspended."
                    )
                self.halt_event.set()
                self.current_concurrency = 1

            elif self.current_ram_pct >= settings.ram_warn_threshold:
                self.halt_event.clear()
                self.current_concurrency = 1
                logger.warning(
                    f"RAM WARNING — {mem.percent:.0f}% used. "
                    f"Concurrency reduced to 1."
                )

            else:
                self.halt_event.clear()
                self.current_concurrency = settings.max_concurrent_scrapers

            await asyncio.sleep(interval_seconds)

    def check(self) -> None:
        """
        Call at the top of every pipeline node.
        Raises ResourceError if halt is active.
        """
        if self.halt_event.is_set():
            raise ResourceError(
                f"Pipeline halted — RAM at {self.current_ram_pct:.0%}. "
                f"Threshold: {settings.ram_halt_threshold:.0%}. "
                f"Free some memory and retry."
            )

    @property
    def semaphore(self) -> asyncio.Semaphore:
        """Returns a Semaphore sized to current safe concurrency."""
        return asyncio.Semaphore(self.current_concurrency)

    def report(self) -> dict:
        mem = psutil.virtual_memory()
        return {
            "ram_pct": round(mem.percent, 1),
            "used_gb": round(mem.used / 1e9, 2),
            "total_gb": round(mem.total / 1e9, 2),
            "concurrency": self.current_concurrency,
            "halted": self.halt_event.is_set(),
        }


# Singleton — import this everywhere
monitor = ResourceMonitor()
