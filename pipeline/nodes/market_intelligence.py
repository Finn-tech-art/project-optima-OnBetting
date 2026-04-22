from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.resource_monitor import monitor, ResourceError
from intelligence.anti_bus import AntiBusAnalyzer
from intelligence.keeper_ref import KeeperRefAnalyzer
from intelligence.volatility_guard import VolatilityGuard
from intelligence.market_selector import calculate_optimal_market
from intelligence.over_goals import compute_over_1_5_probability
from intelligence.db import IntelligenceDB

anti_bus = AntiBusAnalyzer()
keeper_ref_analyzer = KeeperRefAnalyzer()
volatility_guard = VolatilityGuard()


async def market_intelligence(state: PipelineState) -> PipelineState:
    """
    Market Intelligence Layer (between Gate 7 and Gate 8).

    Runs four sub-systems on every risk-engine survivor:
      1. Anti-Bus Analyzer   — detect parking-the-bus scenarios
      2. Keeper-Ref Multiplier — PSxG +/- and referee home bias
      3. Volatility Guard    — rotation index kill switch
      4. Market Selector     — route to Win / DNB / Over 1.5 / Corners / Skip
    """
    monitor.check()
    state.setdefault("intelligence_passed", [])

    db = IntelligenceDB()
    passed = []

    for match in state.get("risk_passed", []):
        try:
            monitor.check()
            ctx = match.context

            # ── 1. Anti-Bus ──────────────────────────────────────────────
            home_stats = db.get_corner_stats(match.home_team, is_home=True) or {}
            away_stats = db.get_corner_stats(match.away_team, is_home=False) or {}
            bus_score = anti_bus.compute_bus_score(home_stats, away_stats)
            match.bus_score = round(bus_score, 3)

            # ── 2. Keeper-Ref ────────────────────────────────────────────
            home_psxg = db.get_keeper_psxg(match.home_team) or 0.0
            away_psxg = db.get_keeper_psxg(match.away_team) or 0.0
            keeper_adj = keeper_ref_analyzer.keeper_adjustment(home_psxg, away_psxg,
                                                               match.recommended_outcome)

            ref_profile = db.get_referee_profile(ctx.referee_name) if ctx else None
            ref_adj = keeper_ref_analyzer.referee_adjustment(
                ref_profile,
                favourite_is_home=(match.recommended_outcome == "home")
            )

            match = keeper_ref_analyzer.apply(match, keeper_adj, ref_adj)
            match.keeper_ref_adjustment = round(keeper_adj + ref_adj, 4)

            # ── 3. Volatility Guard ───────────────────────────────────────
            rotation = volatility_guard.assess(match, ctx)

            # ── 4. Over 1.5 probability ───────────────────────────────────
            if ctx:
                over_prob = compute_over_1_5_probability(
                    ctx.home_xg_for, ctx.home_xg_against,
                    ctx.away_xg_for, ctx.away_xg_against,
                )
            else:
                over_prob = 0.70
            match.over_1_5_prob = round(over_prob, 4)

            # ── 5. Market Selector ────────────────────────────────────────
            decision = calculate_optimal_market(
                match, bus_score, keeper_adj, ref_adj, rotation, over_prob
            )
            match.market_decision = decision

            if decision.market.value == "skip":
                state["errors"].append(
                    f"MarketIntelligence SKIP '{match.display_name}': {decision.reason}"
                )
                continue

            # Cache for UI display
            db.cache_analysis(match.id, {
                "market": decision.market.value,
                "specific": decision.specific_market,
                "confidence": decision.confidence,
                "reason": decision.reason,
            })

            passed.append(match)

        except ResourceError:
            logger.critical("RAM limit — halting Market Intelligence")
            break
        except Exception as e:
            logger.error(f"MarketIntelligence failed for '{match.display_name}': {e}")
            state["errors"].append(f"MarketIntelligence: {match.display_name} — {e}")

    state["intelligence_passed"] = passed
    logger.info(f"MarketIntelligence: {len(passed)} matches routed")
    return state
