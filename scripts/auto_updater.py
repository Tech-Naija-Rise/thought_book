from PyQt5.QtWidgets import (
    QDialog, QProgressBar, QLabel, QVBoxLayout, QPushButton
)
from PyQt5.QtCore import Qt, QCoreApplication
from PyQt5.QtWidgets import QDialog, QProgressBar, QLabel, QVBoxLayout
from PyQt5.QtWidgets import QLabel, QProgressBar, QPushButton, QVBoxLayout
from PyQt5.QtCore import Qt
from .threading_ import Signals
import logging
import requests


from packaging import version

from .constants import (TNR_BMTB_WEBPAGE, logging, APP_VERSION,
                        APP_NAME, TNR_BMTB_SERVER)


class AutoUpdater:
    """Check for and download signed-by-distribution application updates."""

    def get_update_available(self):
        return self.update_available

    def __init__(self, parent):
        self.parent = parent
        self.update_available = False
        self.latest_version = None
        self.download_url = None
        self.notes = ""

    def _check(self, signal: Signals):
        """Query the configured update service and compare semantic versions."""
        try:

            # signal.progress.emit("started")
            response = requests.post(
                f"{TNR_BMTB_SERVER}/check_updates",
                json={
                    "app_name": APP_NAME,
                    "app_version": APP_VERSION
                },
                timeout=10
            )

            response.raise_for_status()
            data = response.json()

            latest_version = data.get("latest_version", "")
            url = data.get("url", "")
            notes = data.get("notes", "")

            if not latest_version or not url:
                self.update_available = False
                signal.finished.emit()
                return False

            self.latest_version = latest_version
            self.download_url = url
            self.notes = notes

            if version.parse(latest_version) > version.parse(APP_VERSION):
                self.update_available = True
                logging.info(
                    f"Update available: {APP_VERSION} -> {latest_version}"
                )
                signal.finished.emit()
                return True

            self.update_available = False
            logging.info("Software is up to date")
            signal.finished.emit()
            return False

        except Exception as e:
            self.update_available = None
            logging.error(f"Update check failed: {e}")
            signal.finished.emit()
            return None

    def open_download_site(self, signal:Signals):
        try:
            import webbrowser as wb
            wb.open_new_tab(f"{TNR_BMTB_WEBPAGE}")
            signal.finished.emit()
        except:
            signal.error.emit()
        