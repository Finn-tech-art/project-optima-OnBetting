from __future__ import annotations
from intelligence.db import IntelligenceDB


def get_performance_summary(last_n: int = 100) -> dict:
    """
    Pull recent outcomes from SQLite and compute performance metrics.
    Uses unit-based P&L (1 unit = 2 KES stake).
    """
    db = IntelligenceDB()
    rows = db.conn.execute("""
        SELECT market, predicted_prob, was_correct, brier, resolved_at
        FROM outcomes
        WHERE was_correct IS NOT NULL
        ORDER BY resolved_at DESC
        LIMIT ?
    """, [last_n]).fetchall()

    if not rows:
        return _empty_summary()

    total = len(rows)
    wins = sum(1 for r in rows if r["was_correct"])
    losses = total - wins
    win_rate = round(wins / total, 4) if total else 0.0

    briers = [r["brier"] for r in rows if r["brier"] is not None]
    avg_brier = round(sum(briers) / len(briers), 4) if briers else None

    # Simulated P&L: +1 unit per win, -1 unit per loss (simplified, no odds)
    pnl_units = wins - losses
    roi_pct = round(pnl_units / total * 100, 2) if total else 0.0

    # By market
    market_stats: dict[str, dict] = {}
    for r in rows:
        m = r["market"] or "unknown"
        if m not in market_stats:
            market_stats[m] = {"total": 0, "wins": 0}
        market_stats[m]["total"] += 1
        if r["was_correct"]:
            market_stats[m]["wins"] += 1

    for m, s in market_stats.items():
        s["win_rate"] = round(s["wins"] / s["total"], 3) if s["total"] else 0.0

    return {
        "total_predictions": total,
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "avg_brier": avg_brier,
        "pnl_units": pnl_units,
        "roi_pct": roi_pct,
        "by_market": market_stats,
    }


def _empty_summary() -> dict:
    return {
        "total_predictions": 0,
        "wins": 0,
        "losses": 0,
        "win_rate": 0.0,
        "avg_brier": None,
        "pnl_units": 0,
        "roi_pct": 0.0,
        "by_market": {},
    }
