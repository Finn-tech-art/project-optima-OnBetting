from __future__ import annotations
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QFrame
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from core.models import TieredSlip


class StatCard(QFrame):
    def __init__(self, label: str, value: str = "—", accent: str = "#58a6ff",
                 parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFixedHeight(72)
        self.setMinimumWidth(130)
        self.setObjectName("stat_card")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)

        self._lbl_label = QLabel(label.upper())
        self._lbl_label.setStyleSheet(
            "color: #8b949e; font-size: 10px; letter-spacing: 0.8px;"
        )

        self._lbl_value = QLabel(value)
        self._lbl_value.setStyleSheet(
            f"color: {accent}; font-size: 20px; font-weight: 700;"
        )

        lay.addWidget(self._lbl_label)
        lay.addWidget(self._lbl_value)
        self.setStyleSheet(
            "QFrame#stat_card {"
            "  background-color: #161b22;"
            "  border: 1px solid #21262d;"
            "  border-radius: 8px;"
            "}"
        )

    def set_value(self, value: str) -> None:
        self._lbl_value.setText(value)


class StatsPanel(QWidget):
    """Row of stat cards above the main match table."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        self._card_legs     = StatCard("Total legs",     "—",    "#3fb950")
        self._card_odds     = StatCard("Combined odds",  "—",    "#58a6ff")
        self._card_payout   = StatCard("Payout (KES)",   "—",    "#d2a8ff")
        self._card_matches  = StatCard("Scraped",        "—",    "#8b949e")
        self._card_brier    = StatCard("Brier (50)",     "—",    "#ffa657")

        for card in [self._card_legs, self._card_odds, self._card_payout,
                     self._card_matches, self._card_brier]:
            lay.addWidget(card)
        lay.addStretch()

    def update_from_slip(self, slip: TieredSlip) -> None:
        self._card_legs.set_value(str(slip.total_games))
        self._card_odds.set_value(f"{slip.combined_odds:,.0f}×")
        self._card_payout.set_value(f"{slip.expected_payout:,.0f}")

    def update_scraped(self, count: int) -> None:
        self._card_matches.set_value(str(count))

    def update_brier(self, brier: float | None) -> None:
        self._card_brier.set_value(f"{brier:.3f}" if brier is not None else "—")
