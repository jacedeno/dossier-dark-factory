"""Password hashing with scrypt (stage-1.md §6), run off the event loop."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets

# Cost chosen so a reset seeding many users and 50 concurrent logins stay well inside their timeouts on 2 vCPU.
_N, _R, _P = 2**13, 8, 1
_KEY_LENGTH = 32
_PREFIX = "scrypt"


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024,
                          dklen=_KEY_LENGTH)


def hash_password_sync(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _derive(password, salt, _N, _R, _P)
    encoded_salt = base64.b64encode(salt).decode("ascii")
    encoded_digest = base64.b64encode(digest).decode("ascii")
    return f"{_PREFIX}${_N}${_R}${_P}${encoded_salt}${encoded_digest}"


def verify_password_sync(password: str, stored: str) -> bool:
    try:
        prefix, n, r, p, salt, digest = stored.split("$")
        if prefix != _PREFIX:
            return False
        expected = base64.b64decode(digest)
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(expected, actual)


def is_valid_hash(stored: object) -> bool:
    """Whether ``stored`` has the shape this module writes (used to vet imported state)."""
    if not isinstance(stored, str):
        return False
    parts = stored.split("$")
    return len(parts) == 6 and parts[0] == _PREFIX and all(part.isdigit() for part in parts[1:4])


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(hash_password_sync, password)


async def hash_passwords(passwords: list[str]) -> list[str]:
    return list(await asyncio.gather(*(hash_password(p) for p in passwords)))


async def verify_password(password: str, stored: str) -> bool:
    return await asyncio.to_thread(verify_password_sync, password, stored)
