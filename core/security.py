import os
import hashlib
import base64
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from config import USB_MOUNT_POINT, KEY_FILENAME


class SecurityManager:
    def __init__(self):
        self.cipher = None
        self.user_key = None

    def verify_usb_token(self):
        """
        Prüft physische Präsenz des Keys.
        Simuliert hier einen Ordner 'usb_drive', da ich keinen echten Stick bei dir mounten kann.
        """
        key_path = os.path.join(USB_MOUNT_POINT, KEY_FILENAME)

        if not os.path.exists(key_path):
            return False, "HARDWARE TOKEN MISSING"

        try:
            with open(key_path, "rb") as f:
                self.user_key = f.read().strip()

            # Key Validierung (simuliert)
            if len(self.user_key) < 10:
                return False, "TOKEN CORRUPTED"

            return True, "TOKEN VERIFIED"
        except Exception as e:
            return False, str(e)

    def initialize_cipher(self, password: str):
        """
        Erstellt die Verschlüsselung basierend auf USB-Key + Passwort.
        """
        try:
            # Salt sollte idealerweise auch gespeichert werden, hier statisch für Demo
            salt = b'secure_ghost_salt_v1'
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=100000,
            )
            # Kombiniert USB Key und Passwort für maximale Sicherheit
            combined_key = base64.urlsafe_b64encode(kdf.derive(password.encode() + self.user_key))
            self.cipher = Fernet(combined_key)
            return True
        except Exception:
            return False

    def encrypt_data(self, data) -> bytes:
        # Wenn es ein String ist, encodieren. Wenn es schon Bytes sind (Bilder), so lassen.
        if isinstance(data, str):
            data = data.encode()
        return self.cipher.encrypt(data)

    def decrypt_data(self, data: bytes) -> bytes:
        # Gibt jetzt immer BYTES zurück. Der Empfänger muss entscheiden, ob er es zu String decoded.
        return self.cipher.decrypt(data)