from enum import StrEnum, auto


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    DO_NOT_BET = "DO_NOT_BET"


class MarketType(StrEnum):
    WIN = "win"
    DNB = "dnb"
    OVER_1_5 = "over_1_5"
    CORNERS = "corners"
    SKIP = "skip"


class ConfidenceTier(StrEnum):
    ULTRA_BANKER = "ultra_banker"   # >= 88% calibrated prob
    STRONG_BANKER = "strong_banker" # >= 78%
    SOFT_BANKER = "soft_banker"     # >= 70%
    STANDARD = "standard"           # < 70%


class CompetitionType(StrEnum):
    LEAGUE = "league"
    CHAMPIONS_LEAGUE = "champions_league"
    EUROPA_LEAGUE = "europa_league"
    DOMESTIC_CUP = "domestic_cup"
    LEAGUE_CUP = "league_cup"
    FRIENDLY = "friendly"
    NATIONS_LEAGUE = "nations_league"


class Outcome(StrEnum):
    HOME = "home"
    DRAW = "draw"
    AWAY = "away"
