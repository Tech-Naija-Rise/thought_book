"""Isolated SQLCipher proof-of-concept checks.

This module deliberately does not integrate with Thought Book's live database
manager. It creates and destroys only a temporary test database.
"""

from __future__ import annotations

import secrets
import sqlite3 as standard_sqlite3
import tempfile
from pathlib import Path

from sqlcipher3 import dbapi2 as sqlcipher


EXPECTED_CIPHER_VERSION = "4.22.0 community"
PLAINTEXT_MARKER = "THOUGHT_BOOK_SQLCIPHER_POC_PRIVATE_MARKER"


def _connect_with_raw_key(database_path: Path, key: bytes):
    """Open a SQLCipher database using a fresh 256-bit raw key."""
    if len(key) != 32:
        raise ValueError("The SQLCipher test key must be exactly 32 bytes.")

    connection = sqlcipher.connect(str(database_path))
    try:
        # The key is generated internally and hex encoded, so it cannot inject
        # SQL into this PRAGMA statement.
        connection.execute(f"""PRAGMA key = "x'{key.hex()}'" """)
        return connection
    except Exception:
        connection.close()
        raise


def run_smoke() -> str:
    """Verify encrypted storage, wrong-key rejection, and correct-key recovery."""
    with tempfile.TemporaryDirectory(prefix="thought-book-sqlcipher-") as temp_dir:
        database_path = Path(temp_dir) / "encrypted-poc.sqlite3"
        key = secrets.token_bytes(32)

        connection = _connect_with_raw_key(database_path, key)
        try:
            version_row = connection.execute("PRAGMA cipher_version").fetchone()
            cipher_version = version_row[0] if version_row else None
            if cipher_version != EXPECTED_CIPHER_VERSION:
                raise AssertionError(
                    "Unexpected SQLCipher version: "
                    f"{cipher_version!r}; expected {EXPECTED_CIPHER_VERSION!r}"
                )

            connection.execute(
                "CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT, body TEXT)"
            )
            connection.execute(
                "INSERT INTO notes(title, body) VALUES (?, ?)",
                (PLAINTEXT_MARKER, PLAINTEXT_MARKER),
            )
            connection.commit()
        finally:
            connection.close()

        encrypted_bytes = database_path.read_bytes()
        if encrypted_bytes.startswith(b"SQLite format 3\x00"):
            raise AssertionError("The test database has a plaintext SQLite header.")
        if PLAINTEXT_MARKER.encode("ascii") in encrypted_bytes:
            raise AssertionError("The test note marker appears in plaintext on disk.")

        # Verify that the standard-library SQLite engine cannot read this file.
        ordinary_connection = standard_sqlite3.connect(str(database_path))
        try:
            try:
                ordinary_connection.execute(
                    "SELECT name FROM sqlite_master"
                ).fetchall()
            except standard_sqlite3.DatabaseError:
                pass
            else:
                raise AssertionError(
                    "Ordinary SQLite unexpectedly read the encrypted database."
                )
        finally:
            ordinary_connection.close()

        # A wrong key must fail when SQLCipher first reads the encrypted schema.
        wrong_key_connection = _connect_with_raw_key(
            database_path, secrets.token_bytes(32)
        )
        try:
            try:
                wrong_key_connection.execute(
                    "SELECT name FROM sqlite_master"
                ).fetchall()
            except sqlcipher.DatabaseError:
                pass
            else:
                raise AssertionError(
                    "SQLCipher unexpectedly opened the database with a wrong key."
                )
        finally:
            wrong_key_connection.close()

        # The original key must still open the file and recover the exact data.
        reopened = _connect_with_raw_key(database_path, key)
        try:
            integrity = reopened.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise AssertionError(f"Database integrity check failed: {integrity!r}")

            rows = reopened.execute(
                "SELECT title, body FROM notes ORDER BY id"
            ).fetchall()
            if rows != [(PLAINTEXT_MARKER, PLAINTEXT_MARKER)]:
                raise AssertionError("The correct key did not recover the original data.")
        finally:
            reopened.close()

        return cipher_version
