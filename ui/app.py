from __future__ import annotations
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QFont
from loguru import logger
from config.settings import settings
from ui.main_window import MainWindow


def _configure_logging() -> None:
    logger.remove()
    logger.add(sys.stderr, level=settings.log_level, colorize=True,
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")
    logger.add("data/optima.log", level="DEBUG", rotation="10 MB", retention="7 days")


def run() -> None:
    settings.ensure_data_dirs()
    _configure_logging()
    logger.info("Project Optima v4.0 starting...")

    app = QApplication(sys.argv)
    app.setApplicationName("Project Optima")
    app.setOrganizationName("Optima")

    # Load dark theme
    qss_path = Path("ui/styles/dark_theme.qss")
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text())

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    run()
