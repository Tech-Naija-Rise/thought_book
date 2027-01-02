"""Cryptographic tests for password-wrapped vault keys and encrypted notes."""

import pytest
from cryptography.exceptions import InvalidTag
from scripts.password_manager import Cryptography


def test_argon2id_wrapped_dek_and_note_round_trip():
    crypto = Cryptography()
    password = " password with spaces "
    salt = crypto.generate_salt()
    dek = crypto.generate_new_DEK()
    kek = crypto.derive_KEK(password, salt)
    wrapped = crypto.encrypt_DEK(kek, dek)
    assert crypto.decrypt_DEK(kek, wrapped) == dek
    crypto.unlock(password, salt, wrapped, version=crypto.KEY_WRAP_VERSION)
    encrypted = crypto.encrypt_note(crypto.dek, "Line one\nLine two — ✓")
    assert crypto.decrypt_note(crypto.dek, encrypted) == "Line one\nLine two — ✓"
    assert crypto.decrypt_note(crypto.dek, encrypted.decode("ascii")) == "Line one\nLine two — ✓"


def test_argon2id_wrapped_dek_rejects_wrong_password():
    crypto = Cryptography()
    salt = crypto.generate_salt()
    dek = crypto.generate_new_DEK()
    wrapped = crypto.encrypt_DEK(crypto.derive_KEK("correct password", salt), dek)
    wrong_key = crypto.derive_KEK("wrong password", salt)
    with pytest.raises(InvalidTag):
        crypto.decrypt_DEK(wrong_key, wrapped)


def test_aes_gcm_detects_wrapped_dek_tampering():
    crypto = Cryptography()
    salt = crypto.generate_salt()
    kek = crypto.derive_KEK("correct password", salt)
    wrapped = bytearray(crypto.encrypt_DEK(kek, crypto.generate_new_DEK()))
    wrapped[-3] = ord("A") if wrapped[-3] != ord("A") else ord("B")
    with pytest.raises(Exception):
        crypto.decrypt_DEK(kek, bytes(wrapped))
