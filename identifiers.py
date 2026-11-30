"""Application identifier helpers.

UUIDv7 keeps creation time in the leading 48 bits, so its 16-byte database
representation has useful insertion locality while remaining globally unique.
"""

from __future__ import annotations

import secrets
import time
import uuid


def new_uuid7() -> uuid.UUID:
    """Return an RFC 9562 UUIDv7 using the standard library and secure randomness."""
    timestamp_ms = time.time_ns() // 1_000_000
    if timestamp_ms >= 1 << 48:
        raise OverflowError("UUIDv7 timestamp exceeds 48 bits")

    random_a = secrets.randbits(12)
    random_b = secrets.randbits(62)
    value = (
        (timestamp_ms << 80)
        | (0x7 << 76)
        | (random_a << 64)
        | (0b10 << 62)
        | random_b
    )
    return uuid.UUID(int=value)


def uuid_to_db(value: uuid.UUID) -> bytes:
    """Convert a UUID to the BINARY(16) representation used by MySQL."""
    return value.bytes


def uuid_from_db(value: bytes) -> uuid.UUID:
    """Convert a MySQL BINARY(16) value back to a UUID."""
    if len(value) != 16:
        raise ValueError("A database UUID must contain exactly 16 bytes")
    return uuid.UUID(bytes=value)

