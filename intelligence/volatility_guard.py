from __future__ import annotations
from dataclasses import dataclass, field
from core.enums import CompetitionType
from intelligence.db import IntelligenceDB
from config.settings import settings


@dataclass
class RotationAssessment:
    team: str
    score: float
    kill_switch: bool
    reasons: list[str] = field(default_factory=list)


class VolatilityGuard:

    def assess(self, match, ctx) -> RotationAssessment:
        """
        Compute rotation probability 0–1 for the backed team.
        Returns RotationAssessment with kill_switch=True if score >= threshold.
        """
        if not ctx:
            return RotationAssessment(team=match.home_team, score=0.0, kill_switch=False)

        team = match.home_team if match.recommended_outcome == "home" else match.away_team
        score = 0.0
        reasons = []

        # Dead rubber — strongest signal
        if ctx.is_dead_rubber:
            score += 0.70
            reasons.append("Dead rubber — squad rotation near-certain")

        # Fixture congestion
        games_14d = ctx.home_games_last_14d if team == match.home_team else ctx.away_games_last_14d
        if games_14d >= 4:
            score += 0.30
            reasons.append(f"{games_14d} games in 14 days — heavy congestion")

        # Short rest
        rest = ctx.home_rest_days if team == match.home_team else ctx.away_rest_days
        if rest <= 2:
            score += 0.25
            reasons.append(f"Only {rest}d rest")

        # Cup final proximity
        if ctx.days_to_cup_final is not None and ctx.days_to_cup_final <= 4:
            score += 0.60
            reasons.append(f"Cup final in {ctx.days_to_cup_final}d — squad preservation")

        # European game proximity
        if ctx.days_to_european_game is not None and ctx.days_to_european_game <= 3:
            score += 0.35
            reasons.append(f"European game in {ctx.days_to_european_game}d")

        # Volatile competition type
        if match.competition_type in (CompetitionType.DOMESTIC_CUP, CompetitionType.LEAGUE_CUP, CompetitionType.FRIENDLY):
            score += 0.50
            reasons.append(f"Competition type: {match.competition_type.value}")

        # Manager historical rotation from DB
        try:
            db = IntelligenceDB()
            avg_rot = db.get_manager_rotation_avg(team)
            if avg_rot > 3.5:
                score += 0.20
                reasons.append(f"Manager avg rotation: {avg_rot:.1f} players")
        except Exception:
            pass

        score = min(1.0, round(score, 3))
        kill = score >= settings.rotation_kill_threshold

        return RotationAssessment(
            team=team,
            score=score,
            kill_switch=kill,
            reasons=reasons,
        )
