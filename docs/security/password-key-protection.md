# Password-based vault-key protection

## Goal

New vaults do not store a separate password hash. The password derives a
key-encryption key (KEK), which authenticates and decrypts the random
data-encryption key (DEK). Successful authenticated decryption is the unlock
check. This does not prevent offline password guessing: an attacker with the
database can still test guesses, so the KDF must be deliberately expensive.

## Version 2 format

- KDF: Argon2id, version 19.
- Parameters: 19,456 KiB memory, 2 passes, 1 lane.
- Salt: 16 random bytes, freshly generated when a password is set or changed.
- KEK: 32 bytes.
- DEK: existing random Fernet key used to encrypt note bodies.
- Key wrapping: AES-256-GCM with a fresh 12-byte nonce and 128-bit tag.
- Associated data: `thought-book-vault-dek:v2`.
- Stored `encDEK`: URL-safe base64 of nonce followed by ciphertext and tag.
- Stored `key_wrap_version`: `2`; stored `kdf`: `argon2id`.

The separate `password_hash` config entry is not written for new vaults.

## Existing vaults

A vault without `key_wrap_version=2` is treated as legacy. On a successful
password attempt, the app decrypts the old Fernet-wrapped DEK using the existing
PBKDF2-HMAC-SHA256 (600,000 iteration) format. It does not consult the legacy
SHA-256 `password_hash` value. It then creates and verifies a version-2
AES-GCM wrapper. The new wrapper and deletion of `password_hash` are committed
in one SQLite transaction. Note rows and their existing Fernet ciphertexts
are not rewritten.

If the migration transaction fails, SQLite rolls it back. The valid user is
still allowed to unlock with the original in-memory DEK; old database
credentials remain intact and the app reports that the upgrade was deferred.
The next successful unlock can retry the migration.

## Password changes

Password changes decrypt the existing DEK with the current password and wrap
the same DEK with a new Argon2id-derived KEK, fresh salt and fresh AES-GCM
nonce. Note ciphertexts are not re-encrypted.

## Limits and future work

This change protects the DEK wrapper and removes the separate fast SHA-256
password verifier. It does not encrypt SQLite titles, configuration metadata,
or the database structure. It does not prevent offline password guessing;
users still need strong passwords. Python cannot guarantee reliable zeroization
of immutable key objects from process memory. Argon2id parameters should be
benchmarked on supported lower-end Windows hardware before release.
