#!/usr/bin/env python
"""
export_predictions.py — Export all SQLite outcomes to CSV for offline analysis.

Usage:
    uv run python scripts/export_predictions.py
    uv run python scripts/export_predictions.py --out my_results.csv
"""
from __future__ import annotations
import sys
import csv
import argparse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import settings
from intelligence.db import IntelligenceDB

settings.ensure_data_dirs()


def export(out_path: str) -> None:
    db = IntelligenceDB()
    rows = db.conn.execute("""
        SELECT prediction_id, match_id, market, predicted_prob,
               actual_result, was_correct, brier, resolved_at, created_at
        FROM outcomes
        ORDER BY resolved_at DESC
    """).fetchall()

    if not rows:
        print("No outcomes to export yet.")
        return

    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "prediction_id", "match_id", "market", "predicted_prob",
            "actual_result", "was_correct", "brier", "resolved_at", "created_at"
        ])
        for row in rows:
            writer.writerow(list(row))

    print(f"Exported {len(rows)} outcomes to {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Project Optima outcomes to CSV")
    parser.add_argument(
        "--out",
        default=f"data/exports/outcomes_{datetime.now():%Y%m%d_%H%M}.csv",
        help="Output CSV file path"
    )
    args = parser.parse_args()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    export(args.out)


if __name__ == "__main__":
    main()
