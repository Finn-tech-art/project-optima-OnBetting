from __future__ import annotations
import asyncio
from datetime import datetime
from PySide6.QtCore import QThread, Signal
from loguru import logger
from core.models import TieredSlip


class PipelineWorker(QThread):
    """
    Runs the full 9-gate LangGraph pipeline in a background thread.
    Emits slip_ready when done, or error on failure.
    Accepts raw match dicts from the ScrapeWorker.
    """
    slip_ready = Signal(object)       # TieredSlip
    progress = Signal(str)            # Gate name currently running
    error = Signal(str)

    def __init__(self, raw_matches: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.raw_matches = raw_matches

    def run(self) -> None:
        self.progress.emit("Initialising pipeline...")
        try:
            from pipeline.graph import pipeline  # lazy import — avoids startup cost

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            initial_state = {
                "raw_matches": self.raw_matches,
                "errors": [],
                "warnings": [],
                "run_id": datetime.utcnow().strftime("%Y%m%d_%H%M%S"),
                "started_at": datetime.utcnow().isoformat(),
            }

            self.progress.emit("Running gates 0–8...")
            result = loop.run_until_complete(pipeline.ainvoke(initial_state))
            loop.close()

            slip: TieredSlip | None = result.get("slip")
            errors = result.get("errors", [])

            if errors:
                for e in errors[:5]:
                    logger.debug(f"Pipeline note: {e}")

            if slip:
                self.progress.emit(
                    f"Done — {slip.total_games} games | "
                    f"{slip.combined_odds:,.0f}x odds | "
                    f"KES {slip.expected_payout:,.0f} payout"
                )
                self.slip_ready.emit(slip)
            else:
                self.error.emit("Pipeline completed but produced no slip. Check logs.")

        except Exception as e:
            logger.exception(f"PipelineWorker fatal error: {e}")
            self.error.emit(str(e))
