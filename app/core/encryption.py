"""
Symmetric encryption for secrets that must be stored at rest, primarily
customer database credentials (database_connections.encrypted_password,
encrypted_connection_string).

Uses Fernet (AES-128 in CBC mode with HMAC authentication) from the
`cryptography` package. The key comes from settings.ENCRYPTION_KEY and
must be a urlsafe-base64-encoded 32-byte key, e.g. generated with:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Never log or return decrypted secrets in API responses.
"""
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class EncryptionError(Exception):
    pass


@lru_cache
def _fernet() -> Fernet:
    try:
        return Fernet(settings.ENCRYPTION_KEY.encode())
    except Exception as exc:  # invalid key format/length
        raise EncryptionError(
            "ENCRYPTION_KEY is not a valid Fernet key. Generate one with "
            "`python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"` "
            "and set it in your .env file."
        ) from exc


def encrypt_value(plaintext: str | None) -> str | None:
    """Encrypt a plaintext string for storage. Returns None if input is None/empty."""
    if not plaintext:
        return None
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_value(ciphertext: str | None) -> str | None:
    """Decrypt a stored ciphertext string. Returns None if input is None/empty."""
    if not ciphertext:
        return None
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise EncryptionError(
            "Could not decrypt stored value — it may have been encrypted with a "
            "different ENCRYPTION_KEY, or the stored value is corrupted."
        ) from exc
