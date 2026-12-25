"""RFC 6238 time-based one-time passwords (SHA-1, 6 digits, 30 s)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP_SECONDS = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def matching_step(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """Return the time step matching `code` (±1 step of drift), refusing replays."""
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code.strip()):
            return step
    return None


def provisioning_uri(secret: str, username: str) -> str:
    return f"otpauth://totp/PrismBI:{quote(username)}?secret={secret}&issuer=PrismBI"
