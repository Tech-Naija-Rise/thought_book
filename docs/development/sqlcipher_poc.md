# SQLCipher proof of concept

## Scope

This branch tests whether the pinned `sqlcipher3` package can:

- create an encrypted SQLite database using a fresh 256-bit key;
- keep the SQLite header and a known note marker out of plaintext;
- reject access by ordinary Python SQLite;
- reject a wrong encryption key;
- reopen the database with the correct key and pass an integrity check; and
- perform the same checks from a standalone Windows executable built with PyInstaller.

The expected cipher implementation is SQLCipher 4.22.0. The bundled community
build reports `4.22.0 community` through `PRAGMA cipher_version`.

## Run locally on Windows

Use the repository's Python 3.12 environment:

```cmd
python -m pip install -r requirements-dev.txt
python -m pytest tests\test_sqlcipher_poc.py -q
python -m PyInstaller --noconfirm --clean --onefile --hidden-import sqlcipher3._sqlite3 --name sqlcipher-poc-smoke scripts\sqlcipher_poc_smoke.py
dist\sqlcipher-poc-smoke.exe
```

The executable should print a line beginning with
`SQLCIPHER_POC_OK sqlcipher=4.22.0 community`.

## Safety boundary

This is an isolated experiment. It does not change `DatabaseManager`,
`PasswordManager`, the existing user database, or any migration behavior.
The test creates its database in a temporary directory and deletes it when
finished. SQLCipher is in development requirements only; it is not yet an
application runtime dependency.

The `sqlcipher3` 0.7.0 PyPI release has no published provenance attestation.
That is a supply-chain concern to resolve before considering this package for
production use. A successful proof of concept is not a security audit or
approval to migrate user data.
