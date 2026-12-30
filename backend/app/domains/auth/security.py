"""Password hashing (argon2id), opaque tokens, and password policy."""

from __future__ import annotations

import functools
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# argon2-cffi defaults follow RFC 9106's second recommended profile (argon2id, t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()


@functools.cache
def _dummy_hash() -> str:
    """Hash used for timing equalisation when an account does not exist. Made on first use,
    not at import: on a 0.1-CPU host, hashing at import added about 14 s to every start."""
    return _hasher.hash(secrets.token_urlsafe(16))


MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128

# A short list of the most common passwords; length + this list follow NIST SP 800-63B
# guidance (screen known-bad passwords instead of composition rules).
_COMMON = frozenset(
    {
        "1234567890",
        "12345678910",
        "123456789a",
        "qwertyuiop",
        "password1",
        "password12",
        "password123",
        "password1234",
        "1q2w3e4r5t",
        "1qaz2wsx3edc",
        "iloveyou12",
        "qwerty1234",
        "abcdefghij",
        "0123456789",
        "9876543210",
        "1111111111",
        "0000000000",
        "passw0rd123",
        "letmein123",
        "welcome123",
        "admin12345",
        "india12345",
        "india@123",
        "qwerty@123",
        "abc1234567",
        "zaq12wsxcde",
        "princess123",
        "sunshine123",
        "football123",
        "monkey12345",
    }
)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-ish time: always performs one argon2 verification."""
    try:
        return (
            _hasher.verify(password_hash or _dummy_hash(), password) and password_hash is not None
        )
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str | None = None) -> list[str]:
    """Return user-facing guidance; empty list means acceptable."""
    problems: list[str] = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        problems.append(f"Use at most {MAX_PASSWORD_LENGTH} characters.")
    lowered = password.lower()
    if lowered in _COMMON or len(set(lowered)) <= 2:
        problems.append("This password is too common. Try a short phrase of unrelated words.")
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 4 and local in lowered:
            problems.append("Don't include your email address in your password.")
    return problems


def new_token() -> str:
    """256-bit URL-safe random token."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_match(token: str, expected_hash: str) -> bool:
    return hmac.compare_digest(token_hash(token), expected_hash)


def anonymise(value: str, secret: str) -> str:
    """Keyed hash for rate-limit keys and event metadata — never store raw IPs/emails there."""
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()[:32]
