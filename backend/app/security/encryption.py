from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


def _get_fernet() -> MultiFernet:
    # ENCRYPTION_KEY may be "new,old": new secrets use the first key, older ones stay readable.
    keys = [k.strip() for k in get_settings().ENCRYPTION_KEY.split(",") if k.strip()]
    return MultiFernet([Fernet(k.encode("utf-8")) for k in keys])


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive credential string using Fernet symmetric encryption."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted credential string."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored credential with current ENCRYPTION_KEY") from exc
