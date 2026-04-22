from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush
from analytics.performance import get_performance_summary
from analytics.calibration import calibration_summary


class PerformancePanel(QWidget):
    """Analytics tab — win rates, P&L, calibration health."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)

        # Header
        hdr = QLabel("Performance Summary")
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #58a6ff;")
        lay.addWidget(hdr)

        # KPI row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self._lbl_win_rate = self._kpi("Win rate", "—")
        self._lbl_pnl      = self._kpi("P&L (units)", "—")
        self._lbl_roi      = self._kpi("ROI %", "—")
        self._lbl_brier    = self._kpi("Brier (50)", "—")
        for w in [self._lbl_win_rate, self._lbl_pnl, self._lbl_roi, self._lbl_brier]:
            kpi_row.addWidget(w)
        kpi_row.addStretch()
        lay.addLayout(kpi_row)

        # By-market table
        mkt_hdr = QLabel("By market")
        mkt_hdr.setStyleSheet("color: #8b949e; font-size: 11px; text-transform: uppercase;")
        lay.addWidget(mkt_hdr)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Market", "Total", "Wins", "Win rate"])
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setMaximumHeight(200)
        lay.addWidget(self._table)

        lay.addStretch()
        self.refresh()

    def _kpi(self, label: str, value: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(4)
        lbl = QLabel(label.upper())
        lbl.setStyleSheet("color: #8b949e; font-size: 10px; letter-spacing: 0.8px;")
        val = QLabel(value)
        val.setObjectName("val")
        val.setStyleSheet("color: #c9d1d9; font-size: 18px; font-weight: 700;")
        v.addWidget(lbl)
        v.addWidget(val)
        w.setStyleSheet(
            "QWidget { background: #161b22; border: 1px solid #21262d; border-radius: 8px; }"
        )
        w.setFixedHeight(68)
        w.setMinimumWidth(120)
        return w

    def _set_kpi_value(self, widget: QWidget, text: str, color: str = "#c9d1d9") -> None:
        val = widget.findChild(QLabel, "val")
        if val:
            val.setText(text)
            val.setStyleSheet(f"color: {color}; font-size: 18px; font-weight: 700;")

    def refresh(self) -> None:
        perf = get_performance_summary()
        cal  = calibration_summary()

        wr = perf["win_rate"]
        wr_color = "#3fb950" if wr >= 0.60 else "#d29922" if wr >= 0.50 else "#f85149"

        self._set_kpi_value(self._lbl_win_rate, f"{wr * 100:.1f}%", wr_color)
        self._set_kpi_value(self._lbl_pnl,  str(perf["pnl_units"]),
                             "#3fb950" if perf["pnl_units"] >= 0 else "#f85149")
        self._set_kpi_value(self._lbl_roi,  f"{perf['roi_pct']:.1f}%",
                             "#3fb950" if perf["roi_pct"] >= 0 else "#f85149")

        brier = cal["rolling_brier_50"]
        b_color = {"good": "#3fb950", "warn": "#d29922", "poor": "#f85149"}.get(
            cal["brier_status"], "#c9d1d9"
        )
        self._set_kpi_value(self._lbl_brier,
                             f"{brier:.3f}" if brier is not None else "—", b_color)

        # Market breakdown table
        self._table.setRowCount(0)
        for market, stats in perf["by_market"].items():
            row = self._table.rowCount()
            self._table.insertRow(row)
            wr_m = stats["win_rate"]
            color = "#3fb950" if wr_m >= 0.60 else "#d29922" if wr_m >= 0.50 else "#f85149"
            for col, text in enumerate([
                market.replace("_", " ").title(),
                str(stats["total"]),
                str(stats["wins"]),
                f"{wr_m * 100:.1f}%",
            ]):
                item = QTableWidgetItem(text)
                if col == 3:
                    item.setForeground(QBrush(QColor(color)))
                self._table.setItem(row, col, item)
