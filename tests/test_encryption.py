"""Encryption round trips against disposable SQLite test databases."""

import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

# from scripts.api_service import VaultService
from scripts.password_manager import Cryptography


def test_password_wrapped_dek_and_note_round_trip():
    crypto = Cryptography()
    password = " password with spaces "
    salt = crypto.generate_salt()
    dek = crypto.generate_new_DEK()
    kek = crypto.derive_KEK(password, salt)
    wrapped_dek = crypto.encrypt_DEK(kek, dek)

    crypto.unlock(password, salt, wrapped_dek)
    encrypted_note = crypto.encrypt_note(crypto.dek, "Line one\nLine two — ✓")

    assert crypto.dek == dek
    assert crypto.decrypt_note(crypto.dek, encrypted_note) == "Line one\nLine two — ✓"
    assert crypto.decrypt_note(crypto.dek, encrypted_note.decode("ascii")) == (
        "Line one\nLine two — ✓"
    )
