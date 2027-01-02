import os
import string
from scripts.constants import PASS_FILE, APP_PHOTO
from scripts.database_manager import DatabaseManager
from scripts.password_hint import load_password_hint, save_password_hint

from PyQt5.QtGui import QIcon

from PyQt5.QtWidgets import (QLabel, QPushButton,
                             QVBoxLayout,
                             QMessageBox,
                             QDialog,
                             QLineEdit,
                             QFormLayout)
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from argon2.low_level import Type, hash_secret_raw
from Crypto.PublicKey import RSA
from Crypto.Random import get_random_bytes
from Crypto.Cipher import AES, PKCS1_OAEP

import base64
import hmac

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class Cryptography:
    """Password-based vault-key protection and encrypted note primitives."""

    KEY_WRAP_VERSION = "2"
    ARGON2_TIME_COST = 2
    ARGON2_MEMORY_COST = 19_456
    ARGON2_PARALLELISM = 1
    ARGON2_HASH_LEN = 32
    ARGON2_VERSION = 19
    KEY_WRAP_AAD = b"thought-book-vault-dek:v2"

    def __init__(self) -> None:
        self.dek = None
        self.kek = None

    def lock(self):
        self.dek = None
        self.kek = None

    def derive_KEK(self, master_password: str, salt: bytes) -> bytes:
        if not isinstance(master_password, str):
            raise TypeError("Password must be text")
        return hash_secret_raw(
            secret=master_password.encode("utf-8"), salt=salt,
            time_cost=self.ARGON2_TIME_COST,
            memory_cost=self.ARGON2_MEMORY_COST,
            parallelism=self.ARGON2_PARALLELISM,
            hash_len=self.ARGON2_HASH_LEN, type=Type.ID,
            version=self.ARGON2_VERSION,
        )

    @staticmethod
    def derive_legacy_KEK(master_password: str, salt: bytes) -> bytes:
        """Legacy-only PBKDF2 derivation used to unlock and migrate old vaults."""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(), length=32, salt=salt, iterations=600_000,
        )
        return base64.urlsafe_b64encode(kdf.derive(master_password.encode("utf-8")))

    def generate_new_DEK(self):
        return Fernet.generate_key()

    def generate_salt(self):
        return os.urandom(16)

    @staticmethod
    def encrypt_DEK(key: bytes, dek: bytes) -> bytes:
        nonce = os.urandom(12)
        ciphertext = AESGCM(key).encrypt(nonce, dek, Cryptography.KEY_WRAP_AAD)
        return base64.urlsafe_b64encode(nonce + ciphertext)

    @staticmethod
    def decrypt_DEK(key: bytes, encrypted_dek: bytes | str) -> bytes:
        if isinstance(encrypted_dek, str):
            encrypted_dek = encrypted_dek.encode("ascii")
        payload = base64.urlsafe_b64decode(encrypted_dek)
        if len(payload) < 28:
            raise ValueError("Wrapped vault key is truncated")
        return AESGCM(key).decrypt(payload[:12], payload[12:], Cryptography.KEY_WRAP_AAD)

    @staticmethod
    def decrypt_legacy_DEK(key: bytes, encrypted_dek: bytes | str) -> bytes:
        if isinstance(encrypted_dek, str):
            encrypted_dek = encrypted_dek.encode("ascii")
        return Fernet(key).decrypt(encrypted_dek)

    def unlock(self, password, salt, encrypted_dek, version=None):
        """Unlock a DEK using the explicitly selected wrapper format."""
        if str(version or "") == self.KEY_WRAP_VERSION:
            self.kek = self.derive_KEK(password, salt)
            self.dek = self.decrypt_DEK(self.kek, encrypted_dek)
        else:
            self.kek = self.derive_legacy_KEK(password, salt)
            self.dek = self.decrypt_legacy_DEK(self.kek, encrypted_dek)

    def encrypt_note(self, key, text: str):
        if not isinstance(text, str):
            raise TypeError("Note content must be text")
        return Fernet(key).encrypt(text.encode("utf-8"))

    def decrypt_note(self, key, text: bytes | str):
        if isinstance(text, str):
            token = text.encode("ascii")
        elif isinstance(text, (bytes, bytearray, memoryview)):
            token = bytes(text)
        else:
            raise TypeError("Encrypted note content must be text or bytes")
        return Fernet(key).decrypt(token).decode("utf-8")


class SimpleCipher:
    """
    Legacy Caesar-style transformation retained for old experiments only.

    It is not cryptographic protection and is not used by the current vault.
    """

    def __init__(self, key=3) -> None:
        self.alphabet = string.ascii_lowercase
        self.key = key

    def encrypt(self, text: str):
        encoded = ""
        for ch in text:
            c = ord(ch) + self.key % 26
            encoded += chr(c)
        return encoded

    def decrypt(self, text):
        decoded = ""
        for ch in text:
            c = ord(ch) - self.key % 26
            decoded += chr(c)
        return decoded

class SimpleSubstitution:
    """Legacy printable-character substitution; not used for vault encryption."""

    def __init__(self):
        # Only a–i mapped
        self.encode_map = {
            "a": "01", "b": "02", "c": "03",
            "d": "04", "e": "05", "f": "06",
            "g": "07", "h": "08", "i": "09",

            "A": "11", "B": "12", "C": "13",
            "D": "14", "E": "15", "F": "16",
            "G": "17", "H": "18", "I": "19",

        }
        self.encode_map = {
            ch: f"{num}".zfill(2) for num, ch in enumerate(string.printable)}

        self.decode_map = {v: k for k, v in self.encode_map.items()}

    def encrypt(self, text: str) -> str:
        """Apply the legacy printable-character substitution mapping."""
        encoded = ""
        for char in text:
            encoded += self.encode_map.get(char, char)
        return encoded

    def decrypt(self, text: str) -> str:
        decoded = ""
        i = 0
        while i < len(text):
            pair = text[i:i+2]
            if pair in self.decode_map:
                decoded += self.decode_map[pair]
                i += 2
            else:
                decoded += text[i]
                i += 1
        return decoded

class PasswordManager(QDialog):
    """Qt dialog that validates the password and controls vault key access."""

    def __init__(self, db: DatabaseManager, settings_manager, new=False, change=False, parent=None, new_change=False) -> None:

        super().__init__(parent)
        self.setWindowIcon(QIcon(str(APP_PHOTO)))
        self.parent_app = parent
        self.def_password = "user123"
        self.correct = False
        self.db = db
        self.turning_require_password_back_on = new_change
        self.settings_manager = settings_manager
        self.set_new = new
        self.change_pass = change

        self.password_file = PASS_FILE

        self.crypto = Cryptography()

        # do the check from the beginning of the password init
        # check if there are notes in the vault and disallow creating new
        # if self.notes_present():
        #     self.set_new = False

        # NOTE: This is required as the first sanity check.
        

        self.init_ui()

    def has_vault_credentials(self):
        return bool(self.db.get_config("encDEK").strip() and self.db.get_config("salt").strip())

    def _unwrap_current_password(self, password):
        salt_value = self.db.get_config("salt")
        encrypted_dek = self.db.get_config("encDEK")
        if not salt_value or not encrypted_dek:
            raise ValueError("Vault key settings are missing")
        salt = base64.urlsafe_b64decode(salt_value.encode("ascii"))
        version = self.db.get_config("key_wrap_version")
        if version not in ("", Cryptography.KEY_WRAP_VERSION):
            raise ValueError(f"Unsupported vault key format version: {version}")
        if version == Cryptography.KEY_WRAP_VERSION:
            kek = self.crypto.derive_KEK(password, salt)
            dek = self.crypto.decrypt_DEK(kek, encrypted_dek)
        else:
            kek = self.crypto.derive_legacy_KEK(password, salt)
            dek = self.crypto.decrypt_legacy_DEK(kek, encrypted_dek)
        return kek, dek, version

    def _persist_v2_credentials(self, password, dek):
        salt = self.crypto.generate_salt()
        kek = self.crypto.derive_KEK(password, salt)
        encrypted_dek = self.crypto.encrypt_DEK(kek, dek)
        verified_dek = self.crypto.decrypt_DEK(kek, encrypted_dek)
        if not hmac.compare_digest(verified_dek, dek):
            raise ValueError("Vault-key verification failed")
        self.db.set_configs_and_delete(
            {
                "key_wrap_version": Cryptography.KEY_WRAP_VERSION,
                "kdf": "argon2id",
                "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
                "encDEK": encrypted_dek.decode("ascii"),
            },
            delete_keys=("password_hash",),
        )
        self.crypto.kek = kek
        self.crypto.dek = dek

    def notes_present(self):
        """It is always crucial we must have notes to protect. The only time, password_manager(new=True) is allowed, is when there are no notes in the vault."""
        # XXX: inefficient check, soon to change
        return bool(len(self.db.get_all_notes()))

    def encrypt_note(self, key, note_content: str):
        """Delegate note encryption to the vault cryptography primitive."""
        return self.crypto.encrypt_note(key, note_content)

    def decrypt_note(self, key, encrypted_content):
        """Delegate note decryption to the vault cryptography primitive."""
        return self.crypto.decrypt_note(key, encrypted_content)

    def set_message(self, msg, color="#b50000"):
        """only show message when this func is called"""
        if not msg.strip():
            self.status.hide()
            return

        existing = self.status.text().strip()
        if existing:
            self.status.setText(f"{existing}\n{msg}")
        else:
            self.status.setText(f"{msg}")
        self.status.setStyleSheet(f"color:{color};")
        self.status.show()


    def init_ui(self):
        self.setWindowTitle("Enter Password")
        self.setMaximumSize(700, 500)
        self.setMinimumSize(400, 300)
        self.main_layout = QVBoxLayout()
        form_layout = QFormLayout()
        self.new_password_input = QLineEdit()
        self.old_password_input = QLineEdit()
        self.confirm_password_input = QLineEdit()
        self.password_hint_input = QLineEdit()
        self.password_hint_input.setPlaceholderText("Optional reminder, not your password")
        self.password_hint_input.setToolTip(
            "Optional. Write a clue that helps you remember without revealing the password."
        )
        self.status = QLabel()
        self.save_button = QPushButton("Ok")

        

        self.status.setWordWrap(True)
        if self.set_new:
            self.setWindowTitle("Set a New Password")
            self.new_password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow("New Password:", self.new_password_input)
            self.confirm_password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow(
                "Confirm Password:",
                self.confirm_password_input
            )
            form_layout.addRow(
                "Password Hint:",
                self.password_hint_input
            )

            if not self.turning_require_password_back_on:
                self.save_button.clicked.connect(self.okay_new)
            else:
                self.save_button.clicked.connect(
                    lambda: self.okay_resetting_after_require_off())

        elif self.change_pass:
            self.setWindowTitle("Change Password")
            self.old_password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow("Current Password:", self.old_password_input)
            self.new_password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow("New Password:", self.new_password_input)
            self.confirm_password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow(
                "Confirm Password:",
                self.confirm_password_input
            )
            form_layout.addRow(
                "Password Hint:",
                self.password_hint_input
            )
            self.save_button.clicked.connect(self.okay_new_change)

        else:
            
            self.password_input = QLineEdit()
            self.password_input.setEchoMode(QLineEdit.Password)
            form_layout.addRow("Password:", self.password_input)
            self.confirm_password_input = None
            self.new_password_input = None
            self.save_button.clicked.connect(self.okay)

            ps_hint = load_password_hint(self.db, self.settings_manager)
            if ps_hint:
                self.set_message(f"Password Hint: {ps_hint}", "#21ec21")

        self.cancel_button = QPushButton("Quit")
        self.cancel_button.clicked.connect(self.reject)

        # self.status.hide()
        

        self.main_layout.addLayout(form_layout)
        self.main_layout.addWidget(self.save_button)
        self.main_layout.addWidget(self.cancel_button)

        # main_layout.addStretch()
        self.main_layout.insertWidget(0,self.status)

        self.setLayout(self.main_layout)

    def save_password_hint(self):
        """Persist an explicitly entered hint without replacing it with an empty value."""
        return save_password_hint(
            self.db, self.settings_manager, self.password_hint_input.text()
        )

    def save_changed(self, old: str, new: str):
        try:
            _old_kek, dek, _version = self._unwrap_current_password(old)
            self._persist_v2_credentials(new, dek)
            return True
        except Exception as error:
            self.crypto.lock()
            print(f"Could not change vault password: {error}")
            return False

    def okay_new_change(self):
        if not self.validate_inputs():
            return
        old_password = self.old_password_input.text()
        new_password = self.new_password_input.text()
        hint = self.password_hint_input.text()
        if not self.save_changed(old_password, new_password):
            QMessageBox.critical(
                self, "Password Not Changed",
                "The current password was incorrect or the vault could not be updated.",
            )
            return
        if hint.strip():
            self.save_password_hint()
        self.correct = True
        QMessageBox.information(self, "Success", "Password saved successfully.")
        self.accept()

    def okay_new(self):
        password = self.new_password_input.text()
        if not self.validate_inputs():
            return
        dek = self.crypto.generate_new_DEK()
        try:
            self._persist_v2_credentials(password, dek)
        except Exception as error:
            self.crypto.lock()
            QMessageBox.critical(
                self, "Password Not Set",
                "Thought Book could not safely save the vault key. No password was set.",
            )
            print(f"Could not create vault credentials: {error}")
            return
        self.correct = True
        self.save_password_hint()
        QMessageBox.information(self, "Password Set", "Password Set")
        for field in (self.old_password_input, self.new_password_input, self.confirm_password_input):
            if field is not None:
                field.clear()
        self.accept()

    def okay_resetting_after_require_off(self):
        if not self.validate_inputs():
            self.correct = False
            return
        if not self.save_changed(self.def_password, self.confirm_password_input.text()):
            self.correct = False
            QMessageBox.critical(
                self, "Password Not Changed",
                "Thought Book could not safely update the vault password.",
            )
            return
        self.save_password_hint()
        self.correct = True
        self.accept()

    def validate_inputs(self):
        """To be called in every OK call. we must make the user not press okay if """
        if self.set_new:
            if not (self.confirm_password_input.text() == self.new_password_input.text()):
                QMessageBox.critical(
                    self,
                    "Password Mismatch",
                    "Confirm and new Password must match exactly")
                return
        elif self.change_pass:
            new_pass = self.new_password_input.text()
            confirm_pass = self.confirm_password_input.text()
            if new_pass != confirm_pass:
                QMessageBox.warning(
                    self,
                    "Password Mismatch",
                    "The passwords do not match."
                )
                return
        
        return True


    def unlock_DEK(self, password):
        kek, dek, version = self._unwrap_current_password(password)
        self.credential_upgrade_error = False
        if version != Cryptography.KEY_WRAP_VERSION:
            try:
                self._persist_v2_credentials(password, dek)
            except Exception as error:
                # Preserve access if a safe upgrade write is temporarily impossible.
                self.crypto.kek = kek
                self.crypto.dek = dek
                self.credential_upgrade_error = True
                print(f"Legacy vault credential upgrade deferred: {error}")
        else:
            self.crypto.kek = kek
            self.crypto.dek = dek

    def lock_DEK(self):
        """Clear the cryptographic key material held by this dialog instance."""
        self.crypto.lock()

    def okay(self):
        password = self.password_input.text()
        self.password = password
        self.password_input.clear()
        try:
            self.unlock_DEK(password)
        except Exception:
            self.correct = False
            self.crypto.lock()
            QMessageBox.information(
                self, "Unable to Unlock",
                "The password was incorrect, or the vault key data could not be verified.",
            )
            return
        self.correct = True
        if getattr(self, "credential_upgrade_error", False):
            QMessageBox.warning(
                self, "Security Upgrade Deferred",
                "Your vault is unlocked, but its password protection could not be upgraded. "
                "Your existing notes are unchanged. Please try again after resolving the storage issue.",
            )
        self.accept()

    def validate_silent_password(self, password):
        try:
            self.unlock_DEK(password)
        except Exception:
            self.correct = False
            self.crypto.lock()
            return False
        self.correct = True
        return True
