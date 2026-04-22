from __future__ import annotations
import asyncio
import json
import random
from loguru import logger
from groq import Groq
from pipeline.state import PipelineState
from core.models import SyllogismResult
from core.resource_monitor import monitor
from config.settings import settings

_groq_client: Groq | None = None


def _client() -> Groq:
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=settings.groq_api_key)
    return _groq_client


def _build_prompt(match) -> str:
    ctx = match.context
    return f"""You are an elite football analyst using Aristotelian syllogistic reasoning.
Analyze: {match.home_team} vs {match.away_team} ({match.league})

Betika implied prob: {match.implied_prob.get('home', 0):.1%} home / {match.implied_prob.get('draw', 0):.1%} draw / {match.implied_prob.get('away', 0):.1%} away
Pinnacle fair prob: {match.pinnacle_prob.get('home', 0):.1%} home / {match.pinnacle_prob.get('draw', 0):.1%} draw / {match.pinnacle_prob.get('away', 0):.1%} away
Confirmed edge: {match.confirmed_edge:.1%}

STEP 1 — MAJOR PREMISE (statistical baseline):
- ELO: Home {ctx.home_elo:.0f} vs Away {ctx.away_elo:.0f} (gap {ctx.elo_diff:+.0f})
- Home xG/game: {ctx.home_xg_for:.2f} scored | {ctx.home_xg_against:.2f} conceded
- Away xG/game: {ctx.away_xg_for:.2f} scored | {ctx.away_xg_against:.2f} conceded

STEP 2 — MINOR PREMISE 1 (tactical):
- Home possession: {ctx.home_possession:.0f}% | Deep completions: {ctx.home_deep_completions:.1f}
- Away PPDA: {ctx.away_ppda:.1f} (higher = sitting deeper)
- Home shots/game: {ctx.home_shots_for:.1f}

STEP 3 — MINOR PREMISE 2 (squad & physical):
- Home missing: {', '.join(ctx.home_injured + ctx.home_suspended) or 'None known'}
- Away missing: {', '.join(ctx.away_injured + ctx.away_suspended) or 'None known'}
- Home GK available: {ctx.home_goalkeeper_available} | Away GK available: {ctx.away_goalkeeper_available}
- Rest days: Home {ctx.home_rest_days}d | Away {ctx.away_rest_days}d
- Away travel: {ctx.travel_km:.0f}km | Weather: {ctx.weather.condition} (wind {ctx.weather.wind_kmh:.0f}km/h, rain {ctx.weather.rain_mm:.1f}mm)

STEP 4 — MINOR PREMISE 3 (motivation):
- Home position: {ctx.home_league_position} | Pts from relegation: {ctx.home_points_from_safe}
- Away position: {ctx.away_league_position} | Pts from relegation: {ctx.away_points_from_safe}
- Home title race: {ctx.home_title_race} | Away title race: {ctx.away_title_race}
- Dead rubber: {ctx.is_dead_rubber}
- Days to cup final: {ctx.days_to_cup_final or 'N/A'}

Respond ONLY with this JSON (no markdown, no preamble):
{{
  "major_premise": "one sentence",
  "minor_premise_1": "one sentence",
  "minor_premise_2": "one sentence",
  "minor_premise_3": "one sentence",
  "conclusion": "one sentence synthesising all premises",
  "confidence_in_conclusion": 0.00,
  "adjusted_prob_home": 0.00,
  "adjusted_prob_draw": 0.00,
  "adjusted_prob_away": 0.00,
  "recommended_outcome": "home|draw|away",
  "recommended_market": "win|dnb|over_1_5|corners|skip",
  "kill_switch": false,
  "kill_reason": null,
  "cot_notes": "which premise dominated the decision"
}}

Rules:
- probabilities sum to exactly 1.0
- confidence: 0=guess 1=certain
- kill_switch=true if dead rubber, high rotation risk, or contradictory premises
- recommended_market: win if prob>=0.88, dnb if 0.65-0.88, over_1_5 if both teams attack, corners if possession>65 and low xG/shot, skip otherwise"""


async def _syllogize_one(match) -> SyllogismResult | None:
    prompt = _build_prompt(match)
    try:
        resp = _client().chat.completions.create(
            model=settings.groq_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
        )
        raw = resp.choices[0].message.content.strip()
        # Strip possible markdown fences
        raw = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)

        # Normalise probabilities to sum 1.0
        total = data["adjusted_prob_home"] + data["adjusted_prob_draw"] + data["adjusted_prob_away"]
        if total > 0:
            data["adjusted_prob_home"] = round(data["adjusted_prob_home"] / total, 4)
            data["adjusted_prob_draw"] = round(data["adjusted_prob_draw"] / total, 4)
            data["adjusted_prob_away"] = round(data["adjusted_prob_away"] / total, 4)

        return SyllogismResult(**data)

    except json.JSONDecodeError as e:
        logger.error(f"Syllogizer JSON parse error for '{match.display_name}': {e}")
        return None
    except Exception as e:
        logger.error(f"Syllogizer API error for '{match.display_name}': {e}")
        return None


async def syllogizer(state: PipelineState) -> PipelineState:
    """
    Gate 4 — The Syllogizer.
    Sends each match through a 4-premise Aristotelian syllogism via Groq LLM.
    Kills matches where the LLM triggers its kill_switch.
    """
    monitor.check()
    state.setdefault("syllogized", [])

    matches = state.get("enriched", [])
    batch_size = 5
    batches = [matches[i:i+batch_size] for i in range(0, len(matches), batch_size)]

    passed = []
    for i, batch in enumerate(batches):
        monitor.check()
        results = await asyncio.gather(
            *[_syllogize_one(m) for m in batch],
            return_exceptions=True,
        )
        for match, result in zip(batch, results):
            if isinstance(result, Exception) or result is None:
                state["errors"].append(f"Syllogizer failed for '{match.display_name}'")
                continue

            if result.kill_switch:
                state["errors"].append(
                    f"Syllogizer KILL '{match.display_name}': {result.kill_reason}"
                )
                continue

            if result.confidence_in_conclusion < settings.min_syllogizer_confidence:
                state["errors"].append(
                    f"Syllogizer low confidence ({result.confidence_in_conclusion:.2f}) "
                    f"for '{match.display_name}'"
                )
                continue

            match.syllogism = result
            match.adjusted_prob = {
                "home": result.adjusted_prob_home,
                "draw": result.adjusted_prob_draw,
                "away": result.adjusted_prob_away,
            }
            passed.append(match)

        # Rate-limit jitter between batches
        if i < len(batches) - 1:
            await asyncio.sleep(random.uniform(0.5, 1.5))

    state["syllogized"] = passed
    logger.info(f"Syllogizer: {len(passed)}/{len(matches)} matches passed")
    return state
