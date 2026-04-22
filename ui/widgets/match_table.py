from __future__ import annotations
from PySide6.QtWidgets import (
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QFrame
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QBrush
from core.models import TieredSlip, SlipLeg
from core.enums import MarketType

# Column indices
COL_MATCH = 0
COL_LEAGUE = 1
COL_KICKOFF = 2
COL_MARKET = 3
COL_PROB = 4
COL_EDGE = 5
COL_ODDS = 6
COL_RISK = 7
COL_FLAGS = 8

MARKET_COLORS = {
    MarketType.WIN:      "#3fb950",
    MarketType.DNB:      "#58a6ff",
    MarketType.OVER_1_5: "#d2a8ff",
    MarketType.CORNERS:  "#ffa657",
    MarketType.SKIP:     "#f85149",
}

TIER_LABELS = {
    "tier1_dnb":        "TIER 1 — Draw No Bet (15 games)",
    "tier2_over":       "TIER 2 — Over 1.5 Goals (10 games)",
    "tier3_corners_win":"TIER 3 — Corners / Win (5 games)",
}


class SlipTable(QTableWidget):
    """
    Displays the tiered slip — grouped by tier with a header row per tier.
    """
    leg_selected = Signal(object)   # emits SlipLeg on row click

    COLUMNS = ["Match", "League", "Kick-off", "Market", "Prob %", "Edge %", "Odds", "Risk", "Notes"]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setColumnCount(len(self.COLUMNS))
        self.setHorizontalHeaderLabels(self.COLUMNS)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setSortingEnabled(False)
        self.verticalHeader().setVisible(False)

        hdr = self.horizontalHeader()
        hdr.setSectionResizeMode(COL_MATCH, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(COL_LEAGUE, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(COL_KICKOFF, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(COL_MARKET, QHeaderView.ResizeMode.ResizeToContents)
        for col in [COL_PROB, COL_EDGE, COL_ODDS, COL_RISK]:
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(COL_FLAGS, QHeaderView.ResizeMode.Stretch)

        self.cellClicked.connect(self._on_cell_click)
        self._leg_map: dict[int, SlipLeg] = {}

    def load_slip(self, slip: TieredSlip) -> None:
        self.setRowCount(0)
        self._leg_map.clear()

        tiers = [
            ("tier1_dnb",         slip.tier1_dnb),
            ("tier2_over",        slip.tier2_over),
            ("tier3_corners_win", slip.tier3_corners_win),
        ]

        for tier_key, legs in tiers:
            if not legs:
                continue
            self._insert_tier_header(TIER_LABELS[tier_key], len(legs))
            for leg in legs:
                row = self.rowCount()
                self.insertRow(row)
                self._leg_map[row] = leg
                self._fill_row(row, leg)

        # Summary row
        self._insert_summary_row(slip)

    def _insert_tier_header(self, label: str, count: int) -> None:
        row = self.rowCount()
        self.insertRow(row)
        item = QTableWidgetItem(f"  {label} — {count} legs")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        item.setFont(font)
        item.setForeground(QBrush(QColor("#8b949e")))
        item.setBackground(QBrush(QColor("#161b22")))
        self.setItem(row, 0, item)
        self.setSpan(row, 0, 1, len(self.COLUMNS))
        self.setRowHeight(row, 28)

    def _fill_row(self, row: int, leg: SlipLeg) -> None:
        ko = leg.kick_off.strftime("%d %b %H:%M")
        prob_pct = f"{leg.calibrated_prob * 100:.1f}%"
        edge_pct = "—"

        market_label = leg.specific_market or leg.market.value.replace("_", " ").title()
        market_color = MARKET_COLORS.get(leg.market, "#c9d1d9")

        cells = [
            (COL_MATCH,   f"{leg.home_team} vs {leg.away_team}"),
            (COL_LEAGUE,  leg.league[:20]),
            (COL_KICKOFF, ko),
            (COL_MARKET,  market_label),
            (COL_PROB,    prob_pct),
            (COL_EDGE,    edge_pct),
            (COL_ODDS,    f"{leg.odds:.2f}"),
            (COL_RISK,    ""),
            (COL_FLAGS,   ""),
        ]

        for col, text in cells:
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

            if col == COL_MARKET:
                item.setForeground(QBrush(QColor(market_color)))

            if col == COL_PROB:
                p = leg.calibrated_prob
                if p >= 0.85:
                    item.setForeground(QBrush(QColor("#3fb950")))
                elif p >= 0.75:
                    item.setForeground(QBrush(QColor("#d2a8ff")))
                else:
                    item.setForeground(QBrush(QColor("#d29922")))

            self.setItem(row, col, item)

        self.setRowHeight(row, 32)

    def _insert_summary_row(self, slip: TieredSlip) -> None:
        row = self.rowCount()
        self.insertRow(row)
        label = (
            f"  TOTAL: {slip.total_games} legs  |  "
            f"Combined odds: {slip.combined_odds:,.0f}×  |  "
            f"Expected payout: KES {slip.expected_payout:,.0f}"
        )
        item = QTableWidgetItem(label)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        font = QFont()
        font.setBold(True)
        item.setFont(font)
        item.setForeground(QBrush(QColor("#3fb950")))
        item.setBackground(QBrush(QColor("#0d1117")))
        self.setItem(row, 0, item)
        self.setSpan(row, 0, 1, len(self.COLUMNS))
        self.setRowHeight(row, 36)

    def _on_cell_click(self, row: int, _col: int) -> None:
        leg = self._leg_map.get(row)
        if leg:
            self.leg_selected.emit(leg)
