from __future__ import annotations
import csv
from pathlib import Path
from datetime import datetime
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QPushButton, QStatusBar,
    QMessageBox, QFileDialog, QSplitter, QTextEdit, QFrame
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QColor
from loguru import logger

from core.models import TieredSlip, SlipLeg
from core.resource_monitor import monitor
from ui.widgets.match_table import SlipTable
from ui.widgets.stats_panel import StatsPanel
from ui.widgets.performance_panel import PerformancePanel
from ui.workers.scrape_worker import ScrapeWorker
from ui.workers.pipeline_worker import PipelineWorker
from analytics.calibration import calibration_summary


class MainWindow(QMainWindow):

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Project Optima  ·  v4.0")
        self.setMinimumSize(1200, 720)
        self.resize(1400, 820)

        self._raw_matches: list[dict] = []
        self._current_slip: TieredSlip | None = None
        self._scrape_worker: ScrapeWorker | None = None
        self._pipeline_worker: PipelineWorker | None = None

        self._build_ui()
        self._start_ram_timer()

    # ── UI Construction ────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(12, 12, 12, 8)
        root_lay.setSpacing(10)

        # Header bar
        root_lay.addWidget(self._build_header())

        # Tab widget
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_live_tab(),        "Live Matches")
        self._tabs.addTab(self._build_analytics_tab(),   "Analytics")
        self._tabs.addTab(self._build_log_tab(),         "Run Log")
        root_lay.addWidget(self._tabs)

        # Status bar
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._lbl_ram = QLabel("RAM: —")
        self._lbl_ram.setStyleSheet("color: #8b949e; font-size: 11px;")
        self._status.addPermanentWidget(self._lbl_ram)
        self._status.showMessage("Ready")

    def _build_header(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)

        title = QLabel("OPTIMA")
        title.setStyleSheet(
            "color: #58a6ff; font-size: 22px; font-weight: 700; letter-spacing: 3px;"
        )
        sub = QLabel("Adaptive Sports Market Intelligence")
        sub.setStyleSheet("color: #8b949e; font-size: 12px; margin-left: 10px;")

        self._btn_refresh = QPushButton("Scrape & Analyse")
        self._btn_refresh.setObjectName("btn_refresh")
        self._btn_refresh.setFixedWidth(160)
        self._btn_refresh.clicked.connect(self._start_scrape)

        self._btn_export = QPushButton("Export CSV")
        self._btn_export.setObjectName("btn_export")
        self._btn_export.setFixedWidth(100)
        self._btn_export.clicked.connect(self._export_csv)
        self._btn_export.setEnabled(False)

        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addStretch()
        lay.addWidget(self._btn_export)
        lay.addWidget(self._btn_refresh)
        return w

    def _build_live_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(10)

        self._stats_panel = StatsPanel()
        lay.addWidget(self._stats_panel)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self._slip_table = SlipTable()
        self._slip_table.leg_selected.connect(self._on_leg_selected)
        splitter.addWidget(self._slip_table)

        self._detail_box = QTextEdit()
        self._detail_box.setReadOnly(True)
        self._detail_box.setMaximumHeight(160)
        self._detail_box.setPlaceholderText("Click a row to see match details...")
        self._detail_box.setStyleSheet(
            "background: #161b22; color: #8b949e; border: 1px solid #21262d;"
            "border-radius: 6px; font-size: 12px; padding: 8px;"
        )
        splitter.addWidget(self._detail_box)
        splitter.setSizes([560, 140])
        lay.addWidget(splitter)
        return w

    def _build_analytics_tab(self) -> QWidget:
        self._perf_panel = PerformancePanel()
        return self._perf_panel

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)

        self._log_box = QTextEdit()
        self._log_box.setReadOnly(True)
        self._log_box.setStyleSheet(
            "background: #0d1117; color: #3fb950; font-family: monospace; font-size: 12px;"
            "border: 1px solid #21262d; border-radius: 6px;"
        )
        self._log_box.setPlaceholderText("Pipeline log output appears here...")
        lay.addWidget(self._log_box)
        return w

    # ── Workers ────────────────────────────────────────────────────────────────

    def _start_scrape(self) -> None:
        self._btn_refresh.setEnabled(False)
        self._btn_refresh.setText("Scraping...")
        self._status.showMessage("Scraping Betika...")
        self._log("Starting scrape...")

        self._scrape_worker = ScrapeWorker()
        self._scrape_worker.matches_ready.connect(self._on_scrape_done)
        self._scrape_worker.error.connect(self._on_error)
        self._scrape_worker.status.connect(self._status.showMessage)
        self._scrape_worker.start()

    def _on_scrape_done(self, matches: list[dict]) -> None:
        self._raw_matches = matches
        self._stats_panel.update_scraped(len(matches))
        self._log(f"Scraped {len(matches)} matches. Starting pipeline...")
        self._btn_refresh.setText("Analysing...")
        self._status.showMessage(f"{len(matches)} matches — running 9-gate pipeline...")

        self._pipeline_worker = PipelineWorker(matches)
        self._pipeline_worker.slip_ready.connect(self._on_slip_ready)
        self._pipeline_worker.progress.connect(self._status.showMessage)
        self._pipeline_worker.progress.connect(self._log)
        self._pipeline_worker.error.connect(self._on_error)
        self._pipeline_worker.start()

    def _on_slip_ready(self, slip: TieredSlip) -> None:
        self._current_slip = slip
        self._slip_table.load_slip(slip)
        self._stats_panel.update_from_slip(slip)

        cal = calibration_summary()
        self._stats_panel.update_brier(cal.get("rolling_brier_50"))

        self._btn_refresh.setEnabled(True)
        self._btn_refresh.setText("Scrape & Analyse")
        self._btn_export.setEnabled(True)

        msg = (
            f"Slip ready — {slip.total_games} legs | "
            f"KES {slip.expected_payout:,.0f} potential payout"
        )
        self._status.showMessage(msg)
        self._log(msg)

        # Refresh analytics tab
        if hasattr(self, "_perf_panel"):
            self._perf_panel.refresh()

    def _on_leg_selected(self, leg: SlipLeg) -> None:
        ko = leg.kick_off.strftime("%d %b %Y  %H:%M")
        self._detail_box.setPlainText(
            f"{leg.home_team}  vs  {leg.away_team}\n"
            f"League:   {leg.league}\n"
            f"Kick-off: {ko}\n"
            f"Market:   {leg.specific_market}\n"
            f"Odds:     {leg.odds:.2f}\n"
            f"Probability: {leg.calibrated_prob * 100:.1f}%\n"
            f"Confidence:  {leg.confidence * 100:.1f}%"
        )

    def _on_error(self, msg: str) -> None:
        self._log(f"ERROR: {msg}")
        self._status.showMessage(f"Error: {msg[:80]}")
        self._btn_refresh.setEnabled(True)
        self._btn_refresh.setText("Scrape & Analyse")
        QMessageBox.warning(self, "Pipeline Error", msg)

    # ── Export ─────────────────────────────────────────────────────────────────

    def _export_csv(self) -> None:
        if not self._current_slip:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Slip", f"optima_slip_{datetime.now():%Y%m%d_%H%M}.csv",
            "CSV files (*.csv)"
        )
        if not path:
            return
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Match", "League", "Kick-off", "Market", "Specific Market",
                              "Odds", "Calibrated Prob", "Confidence"])
            for leg in self._current_slip.all_legs:
                writer.writerow([
                    f"{leg.home_team} vs {leg.away_team}",
                    leg.league,
                    leg.kick_off.strftime("%d/%m/%Y %H:%M"),
                    leg.market.value,
                    leg.specific_market,
                    leg.odds,
                    f"{leg.calibrated_prob:.4f}",
                    f"{leg.confidence:.4f}",
                ])
        self._status.showMessage(f"Exported to {Path(path).name}")
        self._log(f"Exported slip to {path}")

    # ── RAM Monitor ────────────────────────────────────────────────────────────

    def _start_ram_timer(self) -> None:
        self._ram_timer = QTimer(self)
        self._ram_timer.timeout.connect(self._update_ram)
        self._ram_timer.start(5000)

    def _update_ram(self) -> None:
        report = monitor.report()
        color = "#f85149" if report["halted"] else "#d29922" if report["ram_pct"] > 75 else "#8b949e"
        self._lbl_ram.setText(f"RAM: {report['ram_pct']:.0f}%  {report['used_gb']:.1f}GB")
        self._lbl_ram.setStyleSheet(f"color: {color}; font-size: 11px;")

    # ── Log ────────────────────────────────────────────────────────────────────

    def _log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_box.append(f"[{ts}]  {msg}")
