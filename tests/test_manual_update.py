"""Tests for the explicit, browser-based update flow."""

from scripts import auto_updater
from scripts.auto_updater import AutoUpdater
from scripts.constants import APP_NAME, APP_VERSION, TNR_BMTB_WEBPAGE, TNR_BMTB_SERVER
from scripts.threading_ import Signals


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_manual_check_only_reports_update_and_does_not_open_browser(monkeypatch):
    posted = []
    opened = []

    def fake_post(url, *, json, timeout):
        posted.append((url, json, timeout))
        return FakeResponse(
            {
                "latest_version": "99.0.0",
                "url": "https://example.test/release",
                "notes": "A newer release is available",
            }
        )

    monkeypatch.setattr(auto_updater.requests, "post", fake_post)
    monkeypatch.setattr("webbrowser.open_new_tab", lambda url: opened.append(url))

    updater = AutoUpdater(parent=None)
    signal = Signals()
    finished = []
    signal.finished.connect(lambda: finished.append(True))

    assert updater._check(signal) is True
    assert updater.get_update_available() is True
    assert updater.latest_version == "99.0.0"
    assert updater.download_url == "https://example.test/release"
    assert posted == [
        (
            f"{TNR_BMTB_SERVER}/check_updates",
            {"app_name": APP_NAME, "app_version": APP_VERSION},
            10,
        )
    ]
    assert opened == []
    assert finished == [True]


def test_user_requested_browser_open_goes_to_update_page(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open_new_tab", lambda url: opened.append(url))

    updater = AutoUpdater(parent=None)
    signal = Signals()
    finished = []
    errors = []
    signal.finished.connect(lambda: finished.append(True))
    signal.error.connect(lambda: errors.append(True))

    updater.open_download_site(signal)

    assert opened == [TNR_BMTB_WEBPAGE]
    assert finished == [True]
    assert errors == []


def test_browser_open_failure_emits_error(monkeypatch):
    def fail_to_open(_url):
        raise OSError("browser unavailable")

    monkeypatch.setattr("webbrowser.open_new_tab", fail_to_open)

    updater = AutoUpdater(parent=None)
    signal = Signals()
    finished = []
    errors = []
    signal.finished.connect(lambda: finished.append(True))
    signal.error.connect(lambda: errors.append(True))

    updater.open_download_site(signal)

    assert finished == []
    assert errors == [True]
