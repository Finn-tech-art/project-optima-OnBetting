from __future__ import annotations
from typing import TypedDict
from datetime import datetime
from core.models import Match, TieredSlip


class PipelineState(TypedDict, total=False):
    """
    Shared state dictionary passed between every LangGraph node.
    Each gate reads from one key and writes to the next.
    """
    # Run metadata
    run_id: str
    started_at: str

    # Raw input
    raw_matches: list[dict]           # From Betika scraper

    # Gate outputs (survivors of each gate)
    oracle_passed: list[Match]        # Gate 0: Pinnacle edge confirmed
    sifter_passed: list[Match]        # Gate 1: Odds range + league filter
    cross_passed: list[Match]         # Gate 2: Multi-book edge confirmed
    enriched: list[Match]             # Gate 3: Context signals attached
    syllogized: list[Match]           # Gate 4: LLM syllogism complete
    historian_passed: list[Match]     # Gate 5: Historical memory checked
    calibrated: list[Match]           # Gate 6: Final calibrated probability
    risk_passed: list[Match]          # Gate 7: Risk engine survived
    intelligence_passed: list[Match]  # Market Intelligence layer
    ranked: list[Match]               # Gate 8: Final ranked list

    # Final output
    slip: TieredSlip | None

    # Errors and warnings logged throughout the run
    errors: list[str]
    warnings: list[str]
