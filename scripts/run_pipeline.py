#!/usr/bin/env python
"""
run_pipeline.py — CLI runner for Project Optima.

Usage:
    uv run python scripts/run_pipeline.py
    uv run python scripts/run_pipeline.py --sample     # use fixture data
    uv run python scripts/run_pipeline.py --save       # save slip to JSON
    uv run python scripts/run_pipeline.py --stage scrape  # stop after scrape only
"""
from __future__ import annotations
import asyncio
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger
from config.settings import settings


def _configure_logging() -> None:
    logger.remove()
    logger.add(sys.stdout, level=settings.log_level, colorize=True,
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")


async def run(use_sample: bool = False, save: bool = False,
              stage: str | None = None) -> None:
    settings.ensure_data_dirs()
    _configure_logging()

    # ── Load matches ──────────────────────────────────────────────────────────
    if use_sample:
        fixture_path = Path(__file__).parent.parent / "tests/fixtures/sample_matches.json"
        with open(fixture_path) as f:
            raw_matches = json.load(f)
        logger.info(f"Using {len(raw_matches)} sample fixture matches")
    else:
        from scraper.betika import get_betika_matches
        from scraper.browser import browser_manager
        await browser_manager.start()
        try:
            raw_matches = await get_betika_matches()
        finally:
            await browser_manager.stop()

        logger.info(f"Scraped {len(raw_matches)} matches from Betika")

    if not raw_matches:
        logger.error("No matches to process — exiting")
        return

    if stage == "scrape":
        logger.info(f"Stage=scrape done. {len(raw_matches)} matches available.")
        print(json.dumps(raw_matches[:3], indent=2, default=str))
        return

    # ── Run pipeline ──────────────────────────────────────────────────────────
    from pipeline.graph import pipeline

    initial_state = {
        "raw_matches": raw_matches,
        "errors": [],
        "warnings": [],
        "run_id": datetime.utcnow().strftime("%Y%m%d_%H%M%S"),
        "started_at": datetime.utcnow().isoformat(),
    }

    logger.info("Running 9-gate pipeline...")
    result = await pipeline.ainvoke(initial_state)

    # ── Report errors ─────────────────────────────────────────────────────────
    errors = result.get("errors", [])
    if errors:
        logger.info(f"{len(errors)} pipeline notes (rejections + warnings):")
        for e in errors[:10]:
            logger.debug(f"  {e}")
        if len(errors) > 10:
            logger.debug(f"  ... and {len(errors) - 10} more")

    # ── Print slip ────────────────────────────────────────────────────────────
    slip = result.get("slip")
    if not slip:
        logger.error("Pipeline produced no slip")
        return

    print("\n" + "═" * 70)
    print(f"  PROJECT OPTIMA — TIERED SLIP  ({datetime.now():%d %b %Y  %H:%M})")
    print("═" * 70)

    tiers = [
        ("TIER 1 — Draw No Bet",     slip.tier1_dnb),
        ("TIER 2 — Over 1.5 Goals",  slip.tier2_over),
        ("TIER 3 — Corners / Win",   slip.tier3_corners_win),
    ]
    for tier_label, legs in tiers:
        if not legs:
            continue
        print(f"\n  {tier_label}  ({len(legs)} legs)")
        print("  " + "─" * 66)
        for leg in legs:
            ko = leg.kick_off.strftime("%d %b %H:%M")
            print(
                f"  {leg.home_team:<22} vs {leg.away_team:<22}  "
                f"{leg.specific_market:<20}  "
                f"@{leg.odds:.2f}  {ko}"
            )

    print("\n" + "─" * 70)
    print(f"  Total legs:      {slip.total_games}")
    print(f"  Combined odds:   {slip.combined_odds:,.0f}×")
    print(f"  Stake:           KES {slip.stake:.2f}")
    print(f"  Expected payout: KES {slip.expected_payout:,.0f}")
    print("═" * 70 + "\n")

    # ── Save ──────────────────────────────────────────────────────────────────
    if save:
        out = Path("data") / f"slip_{datetime.utcnow():%Y%m%d_%H%M%S}.json"
        out.parent.mkdir(exist_ok=True)
        with open(out, "w") as f:
            json.dump(
                {
                    "total_games": slip.total_games,
                    "combined_odds": slip.combined_odds,
                    "expected_payout": slip.expected_payout,
                    "stake": slip.stake,
                    "legs": [
                        {
                            "match": f"{l.home_team} vs {l.away_team}",
                            "league": l.league,
                            "market": l.specific_market,
                            "odds": l.odds,
                            "kick_off": l.kick_off.isoformat(),
                            "calibrated_prob": l.calibrated_prob,
                        }
                        for l in slip.all_legs
                    ],
                },
                f, indent=2,
            )
        logger.info(f"Slip saved to {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Project Optima CLI runner")
    parser.add_argument("--sample", action="store_true", help="Use fixture matches (no scraping)")
    parser.add_argument("--save", action="store_true", help="Save slip to JSON")
    parser.add_argument("--stage", choices=["scrape"], help="Stop after a given stage")
    args = parser.parse_args()

    asyncio.run(run(use_sample=args.sample, save=args.save, stage=args.stage))


if __name__ == "__main__":
    main()
