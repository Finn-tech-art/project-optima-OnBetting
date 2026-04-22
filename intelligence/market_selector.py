from __future__ import annotations
from core.models import MarketDecision
from core.enums import MarketType
from intelligence.anti_bus import AntiBusAnalyzer
from config.settings import settings

_anti_bus = AntiBusAnalyzer()


def calculate_optimal_market(
    match,
    bus_score: float,
    keeper_adj: float,
    ref_adj: float,
    rotation,
    over_1_5_prob: float,
) -> MarketDecision:
    """
    Route a match to the optimal betting market.

    Priority:
      1. Kill switches (rotation, dead rubber)  → Skip
      2. Anti-Bus triggered                     → Corners
      3. Calibrated prob >= 0.88               → Win
      4. Calibrated prob 0.65–0.88             → DNB
      5. Over 1.5 prob >= threshold             → Over 1.5
      6. Default                                → Skip
    """
    outcome = match.recommended_outcome
    cal_prob = match.calibrated_prob.get(outcome, 0.0)
    total_adj = keeper_adj + ref_adj

    # ── Kill switches ─────────────────────────────────────────────────────────
    if rotation.kill_switch:
        return MarketDecision(
            market=MarketType.SKIP,
            reason=f"Rotation kill: {rotation.reasons[0] if rotation.reasons else 'rotation risk'}",
        )

    ctx = match.context
    if ctx and ctx.is_dead_rubber:
        return MarketDecision(
            market=MarketType.SKIP,
            reason="Dead rubber — squad rotation certain",
        )

    # ── Anti-Bus → Corners ────────────────────────────────────────────────────
    if bus_score >= settings.bus_score_threshold:
        # Use DB stats to get corner prediction (fallback to basic if no data)
        from intelligence.db import IntelligenceDB
        db = IntelligenceDB()
        home_s = db.get_corner_stats(match.home_team, is_home=True) or {}
        away_s = db.get_corner_stats(match.away_team, is_home=False) or {}
        corner_pred = _anti_bus.predict_corner_total(home_s, away_s, bus_score)

        if corner_pred["line"]:
            return MarketDecision(
                market=MarketType.CORNERS,
                specific_market=corner_pred["line"],
                confidence=bus_score,
                reason=f"Bus score {bus_score:.2f} — dominant possession without penetration",
                expected_corners=corner_pred["expected_total"],
            )

    # ── High confidence Win ────────────────────────────────────────────────────
    if cal_prob >= 0.88:
        return MarketDecision(
            market=MarketType.WIN,
            confidence=min(0.96, cal_prob + total_adj),
            reason=f"High confidence {cal_prob:.1%} + Keeper-Ref {total_adj:+.1%}",
            probability_with_adjustment=min(0.96, cal_prob + total_adj),
        )

    # ── DNB — medium confidence ────────────────────────────────────────────────
    if 0.65 <= cal_prob < 0.88:
        away_prob = match.calibrated_prob.get("away", 0.10)
        dnb_prob = cal_prob / max(cal_prob + away_prob, 0.01)
        return MarketDecision(
            market=MarketType.DNB,
            confidence=round(dnb_prob, 4),
            reason=f"Win prob {cal_prob:.1%} — draw risk removed via DNB",
            dnb_true_prob=round(dnb_prob, 4),
        )

    # ── Over 1.5 goals ────────────────────────────────────────────────────────
    if over_1_5_prob >= settings.over_1_5_min_prob and bus_score < 0.55:
        return MarketDecision(
            market=MarketType.OVER_1_5,
            specific_market="Over 1.5 Goals",
            confidence=round(over_1_5_prob, 4),
            reason=f"High-scoring setup — Over 1.5 prob {over_1_5_prob:.1%}",
            over_1_5_prob=over_1_5_prob,
        )

    return MarketDecision(
        market=MarketType.SKIP,
        reason=f"No market qualifies — cal prob {cal_prob:.1%}, bus {bus_score:.2f}, over {over_1_5_prob:.1%}",
    )
