import re

import bcrypt


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def password_policy_error(password: str, username: str) -> str | None:
    """Return why a new password is unacceptable, or None."""
    if len(password) < 12:
        return "Password must be at least 12 characters."
    if len(password.encode("utf-8")) > 72:
        return "Password must be at most 72 bytes."
    classes = (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]")
    if not all(re.search(c, password) for c in classes):
        return "Password needs upper case, lower case, a digit and a symbol."
    if username.lower() in password.lower():
        return "Password must not contain the username."
    return None
