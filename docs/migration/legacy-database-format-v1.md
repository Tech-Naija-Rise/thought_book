# Legacy database migration contract (format 1)

## Status and scope

This document records the current beta's legacy storage format and sets security requirements for a future migration exporter/importer. It does **not** implement a migration exporter, import routine, or new database schema. The future database design is not approved yet, so this contract deliberately describes the existing format without guessing the destination schema.

The beta must remain usable without the future application. Migration must be an explicit user action, local-only, and must never require uploading notes to a service.

## What the current application stores

The production SQLite database is normally:

`%APPDATA%\\BM\\Thought Book\\BMTbnotes.db`

The current schema created by `scripts/database_manager.py` is:

```sql
CREATE TABLE notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT DEFAULT '',
    is_markdown INTEGER DEFAULT 1
);

CREATE TABLE config (
    key TEXT PRIMARY KEY,
    value TEXT
);
```

Important properties:

- SQLite itself is **not encrypted**.
- Note `content` is stored as a Fernet token (ASCII text) after the vault is initialized and notes are saved through the encrypted note flow.
- Note `title` is not encrypted by the current database layer.
- `is_markdown` is a plain integer flag.
- The current schema has no created-at or updated-at columns. A migration must not invent timestamps or claim to preserve them.
- Note IDs are SQLite integer primary keys. Preserve them as legacy source identifiers; the destination may use a different primary-key type and should retain a source-ID mapping.
- The `config` table includes cryptographic configuration. Known keys include `encDEK`, `salt`, and `password_hash`. Other keys may be present and must be inventoried rather than silently discarded.

## Legacy vault cryptography

The current implementation in `scripts/password_manager.py` uses:

1. A random 32-byte Fernet DEK for note content.
2. A 16-byte random salt.
3. PBKDF2-HMAC-SHA256 with 600,000 iterations and a 32-byte output, URL-safe-base64 encoded for Fernet. This password-derived KEK wraps the DEK.
4. Fernet authenticated encryption for the wrapped DEK and note content.
5. A separate unsalted SHA-256 password comparison value in `config.password_hash`. This value is not the KEK and must never be treated as a secure password verifier by the future application.

The password is not stored in the database. The legacy `password_hash` is sensitive and must not be exposed in an unencrypted export. The app's local database file is not a safe-to-share backup because titles, configuration, and the password comparison hash are readable without unlocking the vault.

This describes the current source implementation; a future importer must validate actual records and must not assume every old database is well-formed or initialized identically.

## Required beta-to-next-version migration behavior

The beta's future migration-export feature must produce a **password-protected encrypted package**, not a raw SQLite copy.

Recommended package design:

- Use a documented, versioned outer container with a small, strictly validated header.
- Create a fresh random export salt for every export. Derive a separate export key from the user's legacy vault password using a reviewed password KDF configuration. Do not reuse the DEK, KEK, database salt, or password hash as the export key.
- Encrypt and authenticate the complete payload with an authenticated encryption format. The encrypted payload should contain the consistent SQLite snapshot and its manifest. Do not leave note titles, config values, password hashes, or note content in plaintext metadata.
- Record the source app version, legacy format version, schema identifier, export creation time, and record counts inside the authenticated payload.
- Take the snapshot using SQLite's backup API (or an equivalent transactionally consistent method) so WAL-mode data is not missed. Never copy a live database file naively.
- Write to a temporary file, flush it, validate the completed package, then atomically rename it to the chosen destination. Do not modify or delete the live database.
- Use restrictive file permissions where supported. Never log passwords, derived keys, decrypted note bodies, or package contents.
- Do not transmit the package or any note data over the network.

The exact container encoding and KDF parameters must be reviewed and fixed in code and tests before release. The current legacy PBKDF2 settings are documented for unlocking the old vault; they are not automatically approved as the export format's long-term KDF policy.

## Required future importer behavior

The future application must:

1. Identify and validate the package version before processing it. Reject unknown versions and unreasonable KDF parameters.
2. Ask the user for the old vault password locally. Never send it to a server.
3. Authenticate and decrypt the package before trusting its contents.
4. Validate the SQLite schema, row types, required config values, record counts, and each note's Fernet token.
5. Unlock the legacy DEK with the old password and decrypt each note before re-encrypting it under the new application's approved key hierarchy.
6. Preserve note content exactly, titles, Markdown flags, and source note IDs (or a durable source-ID mapping). Do not fabricate timestamps or other fields absent from the source.
7. Import transactionally and idempotently. A repeated import must not silently create duplicate notes.
8. Report success only after verifying imported counts and content integrity.
9. Leave the original beta database and migration package untouched. Never delete the source automatically.
10. Handle wrong passwords, damaged packages, unsupported formats, partial imports, and duplicate imports without data loss.

The destination schema, key hierarchy, and any mapping for new tables remain undecided until the future architecture is reviewed and approved.

## Release gates

Do not advertise one-click migration until all of the following exist:

- A tested beta export implementation using an authenticated encrypted package.
- A future importer that supports this documented legacy format.
- Round-trip tests with empty vaults, multiple notes, Unicode, Markdown, long content, malformed rows, wrong passwords, modified ciphertext, and interrupted writes.
- Tests proving titles and sensitive config values are not exposed in the package header or other plaintext fields.
- A test proving the original database is unchanged after both successful and failed exports/imports.
- A manual migration test from an actual beta installation to the candidate next-version build.

Until then, tell beta users to keep their original installation and database. Do not ask them to delete or replace their existing data.
