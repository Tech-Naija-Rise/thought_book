"""End-to-end stability checks for Thought Book's desktop app.

The GUI tests run the real PyQt widgets with Qt's offscreen platform. All
database and settings data is redirected to disposable temporary directories.
"""

from __future__ import annotations

import os
import sqlite3
import logging
import tempfile

# constants.py creates the per-user app directory at import time. Give the
# complete test process its own disposable app-data root before importing it.
_APP_DATA = tempfile.TemporaryDirectory(prefix="thought-book-tests-")
os.environ["APPDATA"] = _APP_DATA.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from cryptography.fernet import Fernet
from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

import note_app
from scripts import database_manager
from scripts.auto_updater import AutoUpdater
from scripts.database_manager import DatabaseManager
from scripts.password_manager import PasswordManager
from scripts.settings_manager import SettingsDialog
from scripts.threading_ import Signals


@pytest.fixture(scope="session")
def qapp():
    """Create one real Qt application for widget interaction tests."""
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(scope="session", autouse=True)
def close_file_logs_before_temp_cleanup():
    """Release the app log file before Windows removes the temporary root."""
    yield
    logging.shutdown()


@pytest.fixture
def window(tmp_path, monkeypatch, qapp):
    """Start the real main window with fresh SQLite and QSettings stores."""
    monkeypatch.setattr(
        database_manager, "TEST_NOTES_DB", str(tmp_path / "notes.sqlite3")
    )
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "settings"))
    QSettings.setPath(QSettings.IniFormat, QSettings.SystemScope, str(tmp_path / "settings"))

    # First-run onboarding is a sequence of blocking dialogs. Its storage and
    # password components are covered separately below; bypass only that flow.
    monkeypatch.setattr(note_app.NoteApp, "begin_onboarding", lambda self, step="set_password": None)
    external_calls = []
    monkeypatch.setattr(
        note_app.AutoUpdater,
        "_check",
        lambda *args, **kwargs: external_calls.append("update"),
    )
    monkeypatch.setattr(
        note_app.LicenseManager,
        "server_ping_and_price_get",
        lambda *args, **kwargs: external_calls.append("license"),
    )
    app_window = note_app.NoteApp(qapp, is_dev=True)
    app_window._test_external_calls = external_calls
    app_window.lock.crypto.dek = Fernet.generate_key()
    app_window.show()
    qapp.processEvents()
    yield app_window
    app_window.autosave_timer.stop()
    app_window.autolock_timer.stop()
    app_window.db.close()
    app_window.close()
    qapp.processEvents()


def test_real_window_supports_note_create_edit_search_and_delete(window, qapp):
    """Drive visible controls and verify encrypted note storage end to end."""
    window.title_entry.setText("First thought")
    window.editor.setPlainText("A private line to remember")
    QTest.mouseClick(window.new_note_btn, Qt.LeftButton)
    qapp.processEvents()

    assert window.get_note_count() == 1
    note_id = window.current_note_id
    assert note_id is not None
    stored = window.db.get_note_content(note_id)[1]
    assert stored != "A private line to remember"
    assert window.decrypt(window.lock.crypto.dek, stored) == "A private line to remember"

    window.refresh_notes_list()
    assert window.notes_list_widget.count() == 1
    QTest.mouseClick(window.notes_list_widget.viewport(), Qt.LeftButton,
                     pos=window.notes_list_widget.visualItemRect(window.notes_list_widget.item(0)).center())
    qapp.processEvents()
    assert window.title_entry.text() == "First thought"
    assert window.editor.toPlainText() == "A private line to remember"

    window.editor.setPlainText("Edited private line")
    window.auto_save_note()
    assert window.decrypt(window.lock.crypto.dek, window.db.get_note_content(note_id)[1]) == "Edited private line"

    window.notes_list_search.setText("Edited")
    qapp.processEvents()
    assert window.notes_list_widget.count() == 1
    window.notes_list_search.setText("no matching text")
    qapp.processEvents()
    assert window.notes_list_widget.count() == 0
    window.notes_list_search.clear()
    qapp.processEvents()
    assert window.notes_list_widget.count() == 1

    window.del_note_btn.click()
    qapp.processEvents()
    assert window.get_note_count() == 0
    assert window.notes_list_widget.count() == 0


def test_window_sidebar_zoom_and_autosave_controls_work(window, qapp):
    window.show()
    qapp.processEvents()
    old_size = window.main_text_size
    old_visibility = window.notes_list_sidebar.isVisible()

    window.notes_toggle_btn.click()
    qapp.processEvents()
    assert window.notes_list_sidebar.isVisible() is not old_visibility
    window.notes_toggle_btn.click()

    window.zoom_in_action.trigger()
    assert window.main_text_size == old_size + 2
    window.zoom_out_action.trigger()
    assert window.main_text_size == old_size
    assert window.settings_manager.editor_font_size == old_size

    window.trigger_autosave()
    assert window.autosave_timer.isActive()


def test_autosave_persists_empty_note_content_and_updated_title(window):
    """Clearing a note must replace its old encrypted body, not leave stale text."""
    window.title_entry.setText("Original title")
    window.editor.setPlainText("Text that will be deleted")
    window.auto_save_note()

    note_id = window.current_note_id
    assert note_id is not None

    window.title_entry.setText("Updated title")
    window.editor.clear()
    window.auto_save_note()

    saved_title, encrypted_content = window.db.get_note_content(note_id)
    assert saved_title == "Updated title"
    assert window.decrypt(window.lock.crypto.dek, encrypted_content) == ""


def test_new_note_creation_failure_keeps_editor_content_and_reports_error(
    window, monkeypatch
):
    """A failed first-note insert must leave the draft visible and editable."""
    window.title_entry.setText("Draft title")
    window.editor.setPlainText("Draft content")

    def fail_create(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(window.db, "create_note", fail_create)
    window.auto_save_note()

    assert window.current_note_id is None
    assert window.title_entry.text() == "Draft title"
    assert window.editor.toPlainText() == "Draft content"
    assert "Could not create this note" in window.statusArea.currentMessage()


def test_autosave_write_failure_keeps_editor_content_and_reports_error(
    window, monkeypatch
):
    """A failed SQLite write must not reload old content over the current edit."""
    window.title_entry.setText("Write failure")
    window.editor.setPlainText("Previously saved content")
    window.auto_save_note()
    note_id = window.current_note_id
    assert note_id is not None

    window.editor.setPlainText("Unsaved edit that must remain visible")

    def fail_write(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(window.db, "save_note_content", fail_write)
    window.auto_save_note()

    assert window.current_note_id == note_id
    assert window.editor.toPlainText() == "Unsaved edit that must remain visible"
    assert "Could not save this note" in window.statusArea.currentMessage()


def test_shutdown_flushes_pending_autosave_before_exit(window, monkeypatch):
    """Closing the app must persist edits whose debounce timer has not fired."""
    window.title_entry.setText("Pending save")
    window.editor.setPlainText("Initial content")
    window.auto_save_note()
    note_id = window.current_note_id
    assert note_id is not None

    window.editor.setPlainText("Last-minute edit")
    window.trigger_autosave()
    assert window.autosave_timer.isActive()

    monkeypatch.setattr(window, "confirm_exit_without_protection", lambda: None)
    window.abouttoquit()

    assert not window.autosave_timer.isActive()
    encrypted_content = window.db.get_note_content(note_id)[1]
    assert window.decrypt(window.lock.crypto.dek, encrypted_content) == "Last-minute edit"


def test_password_dialog_encrypts_vault_and_accepts_only_correct_password(
    window, monkeypatch
):
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    setup = PasswordManager(window.db, window.settings_manager, new=True, parent=window)
    setup.new_password_input.setText("correct horse battery")
    setup.confirm_password_input.setText("correct horse battery")
    setup.password_hint_input.setText("four words")
    setup.okay_new()

    assert window.db.get_config("encDEK")
    assert window.db.get_config("salt")
    assert window.db.get_config("key_wrap_version") == "2"
    assert window.db.get_config("kdf") == "argon2id"
    assert window.db.get_config("password_hash") == ""
    assert window.db.get_config("password_hint") == "four words"

    login = PasswordManager(window.db, window.settings_manager, parent=window)
    assert login.validate_silent_password("correct horse battery") is True
    assert login.crypto.dek
    assert login.validate_silent_password("wrong password") is False


def test_legacy_vault_migrates_on_successful_unlock_without_losing_notes(window):
    import base64
    import hashlib

    password = "legacy vault password"
    salt = os.urandom(16)
    dek = Fernet.generate_key()
    crypto = PasswordManager(window.db, window.settings_manager).crypto
    wrapped = Fernet(crypto.derive_legacy_KEK(password, salt)).encrypt(dek)
    note_cipher = Fernet(dek).encrypt(b"old note remains readable").decode("ascii")
    window.db.set_configs({
        "encDEK": wrapped.decode("ascii"),
        "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
        "password_hash": "legacy hash deliberately does not match the password",
    })
    note_id = window.db.create_note("Legacy note", note_cipher)

    login = PasswordManager(window.db, window.settings_manager, parent=window)
    assert login.validate_silent_password("wrong password") is False
    assert window.db.get_config("password_hash")
    assert login.validate_silent_password(password) is True
    assert login.crypto.dek == dek
    assert window.db.get_config("password_hash") == ""
    assert window.db.get_config("key_wrap_version") == "2"
    assert window.db.get_config("kdf") == "argon2id"
    saved = window.db.get_note_content(note_id)[1]
    assert Fernet(login.crypto.dek).decrypt(saved.encode("ascii")) == b"old note remains readable"


def test_legacy_unlock_survives_failed_upgrade_write(window, monkeypatch):
    import base64
    import hashlib

    password = "legacy vault password"
    salt = os.urandom(16)
    dek = Fernet.generate_key()
    crypto = PasswordManager(window.db, window.settings_manager).crypto
    wrapped = Fernet(crypto.derive_legacy_KEK(password, salt)).encrypt(dek)
    window.db.set_configs({
        "encDEK": wrapped.decode("ascii"),
        "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
        "password_hash": hashlib.sha256(password.encode("utf-8")).hexdigest(),
    })

    def fail_upgrade(*args, **kwargs):
        raise sqlite3.OperationalError("simulated disk write failure")

    monkeypatch.setattr(window.db, "set_configs_and_delete", fail_upgrade)
    login = PasswordManager(window.db, window.settings_manager, parent=window)
    assert login.validate_silent_password(password) is True
    assert login.crypto.dek == dek
    assert login.credential_upgrade_error is True
    assert window.db.get_config("password_hash")
    assert window.db.get_config("key_wrap_version") == ""


def test_vault_credential_upgrade_is_atomic_when_hash_removal_fails(window):
    window.db.set_config("password_hash", "legacy-value")
    window.db.conn.execute("""
        CREATE TRIGGER reject_legacy_hash_delete
        BEFORE DELETE ON config
        WHEN OLD.key = 'password_hash'
        BEGIN
            SELECT RAISE(ABORT, 'hash deletion blocked');
        END
    """)
    window.db.conn.commit()

    with pytest.raises(sqlite3.IntegrityError, match="hash deletion blocked"):
        window.db.set_configs_and_delete(
            {
                "key_wrap_version": "2",
                "kdf": "argon2id",
                "salt": "new-salt",
                "encDEK": "new-wrapped-key",
            },
            delete_keys=("password_hash",),
        )

    assert window.db.get_config("password_hash") == "legacy-value"
    assert window.db.get_config("key_wrap_version") == ""
    assert window.db.get_config("encDEK") == ""


def test_password_change_rewraps_same_dek_and_never_stores_hash(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)
    setup = PasswordManager(window.db, window.settings_manager, new=True, parent=window)
    setup.new_password_input.setText("first password")
    setup.confirm_password_input.setText("first password")
    setup.okay_new()
    original_dek = setup.crypto.dek

    changer = PasswordManager(window.db, window.settings_manager, parent=window)
    assert changer.save_changed("first password", "second password") is True
    assert changer.crypto.dek == original_dek
    assert window.db.get_config("password_hash") == ""
    relogin = PasswordManager(window.db, window.settings_manager, parent=window)
    assert relogin.validate_silent_password("first password") is False
    assert relogin.validate_silent_password("second password") is True
    assert relogin.crypto.dek == original_dek


def test_settings_dialog_controls_persist_preferences(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)
    dialog = SettingsDialog(window.db, PasswordManager, parent=window, is_dev=True)
    dialog.autolock_app.setChecked(False)
    dialog.set_setting(dialog.autolock_app)
    assert window.settings_manager.autolock_enabled is False

    dialog.warn_unprotected.setChecked(False)
    dialog.set_setting(dialog.warn_unprotected)
    assert window.settings_manager.warn_if_unprotected is False
    dialog.close()


def test_database_crud_survives_reopen_and_keeps_config_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(database_manager, "TEST_NOTES_DB", str(tmp_path / "crud.sqlite3"))
    db = DatabaseManager(is_dev_db=True)
    db.set_configs({"sentinel": "kept", "another": "value"})
    note_id = db.create_note("Before", "ciphertext-like-payload")
    db.rename_note(note_id, "After")
    assert dict(db.get_all_notes()[0]) == {"id": note_id, "title": "After"}
    db.save_note_content(note_id, "Saved", "updated-payload")
    assert db.get_note_content(note_id) == ("Saved", "updated-payload")
    db.close()

    reopened = DatabaseManager(is_dev_db=True)
    assert reopened.get_config("sentinel") == "kept"
    assert reopened.get_config("another") == "value"
    assert reopened.get_note_content(note_id) == ("Saved", "updated-payload")
    reopened.clear_database_notes()
    assert reopened.get_all_notes() == []
    assert reopened.get_config("sentinel") == "kept"
    reopened.close()


def test_database_save_rolls_back_when_sqlite_write_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database_manager, "TEST_NOTES_DB", str(tmp_path / "rollback.sqlite3")
    )
    db = DatabaseManager(is_dev_db=True)
    note_id = db.create_note("Stable title", "stable content")
    db.conn.execute("""
        CREATE TRIGGER reject_note_update
        BEFORE UPDATE ON notes
        BEGIN
            SELECT RAISE(ABORT, 'write blocked');
        END
    """)
    db.conn.commit()

    with pytest.raises(sqlite3.IntegrityError, match="write blocked"):
        db.save_note_content(note_id, "Changed title", "changed content")

    assert db.get_note_content(note_id) == ("Stable title", "stable content")
    db.close()


def test_update_check_uses_version_result_without_real_network(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"latest_version": "99.0.0", "url": "https://example.test/release", "notes": "test"}

    monkeypatch.setattr("scripts.auto_updater.requests.post", lambda *args, **kwargs: Response())
    updater = AutoUpdater(parent=None)
    signal = Signals()
    finished = []
    signal.finished.connect(lambda: finished.append(True))

    assert updater._check(signal) is True
    assert updater.get_update_available() is True
    assert updater.download_url == "https://example.test/release"
    assert finished == [True]


def test_entry_points_import_without_running_the_event_loop():
    import main
    import dev

    assert callable(main.main)
    assert callable(dev.dev)


def test_startup_does_not_call_optional_remote_services(window):
    assert window._test_external_calls == []
