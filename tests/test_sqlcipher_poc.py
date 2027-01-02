"""Proof-of-concept tests for the isolated SQLCipher dependency."""

from scripts.sqlcipher_poc import EXPECTED_CIPHER_VERSION, run_smoke


def test_sqlcipher_encrypts_and_recovers_a_temporary_database():
    assert run_smoke() == EXPECTED_CIPHER_VERSION
