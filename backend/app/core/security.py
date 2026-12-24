"""Security utilities for student authentication, PIN hashing, and JWT tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings


def _b64encode_url(data: bytes) -> str:
    """Base64url encode without trailing padding."""
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64decode_url(encoded: str) -> bytes:
    """Base64url decode with padding restored."""
    rem = len(encoded) % 4
    if rem:
        encoded += "=" * (4 - rem)
    return base64.urlsafe_b64decode(encoded.encode("utf-8"))


KEY_FILE_NAME = ".voice2learn-secret-key"


@lru_cache
def _local_key(folder: Path) -> bytes:
    """Read this installation's signing key, creating it on first use next to the database.

    Two servers can start together. Each writes a complete key to its own temporary file,
    then tries to give that file the real name. That step cannot replace an existing file,
    so one server wins, the other reads the winner's key, and nobody sees a partial key.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / KEY_FILE_NAME
    if not path.exists():
        _create_key(path)
    key = path.read_bytes().strip()
    if len(key) < 32 or not key.isascii():
        raise RuntimeError(
            f"The signing key in {path} is incomplete, so nobody can sign in. It was not changed. "
            "Restore this file from a backup if you have one. Otherwise move it to another folder "
            "and restart: a new key is made and learners sign in again. Their progress is safe."
        )
    return key


def _create_key(path: Path) -> None:
    temporary = path.with_name(f"{KEY_FILE_NAME}.{secrets.token_hex(8)}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as file:
            file.write(secrets.token_urlsafe(48))
            file.flush()
            os.fsync(file.fileno())
        try:
            # Both calls refuse to replace an existing file. On Linux and macOS, rename would.
            os.rename(temporary, path) if os.name == "nt" else os.link(temporary, path)
        except FileExistsError:
            pass  # Another server was first. Its key is used.
    finally:
        temporary.unlink(missing_ok=True)


def _signing_key() -> bytes:
    settings = get_settings()
    if settings.secret_key:
        return settings.secret_key.encode("utf-8")
    return _local_key(Path(settings.database_path).resolve().parent)


def pin_version(pin_hash: str) -> str:
    """Identify the PIN a session was opened with, so changing the PIN ends old sessions."""
    return hashlib.sha256(pin_hash.encode("utf-8")).hexdigest()[:16]


def hash_pin(pin: str) -> str:
    """Hash a numeric student PIN with PBKDF2-HMAC-SHA256 and a cryptographically secure random salt."""
    if not pin or len(pin) < 4:
        raise ValueError("PIN must be at least 4 digits")
    salt = secrets.token_bytes(16)
    iterations = 100_000
    derived = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return f"pbkdf2:sha256:{iterations}${salt.hex()}${derived.hex()}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Verify a student PIN against a stored PBKDF2 hash using constant-time comparison."""
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        header, salt_hex, hash_hex = stored_hash.split("$")
        parts = header.split(":")
        if len(parts) != 3 or parts[0] != "pbkdf2" or parts[1] != "sha256":
            return False
        iterations = int(parts[2])
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        computed = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
        return secrets.compare_digest(computed, expected)
    except Exception:
        return False


def create_access_token(
    data: dict[str, Any],
    expires_delta_seconds: int = 30 * 86400,
) -> str:
    """Create an RFC 7519 compliant JSON Web Token (HS256) signed with application secret key."""
    secret_key = _signing_key()

    now = int(time.time())
    payload = dict(data)
    payload["iat"] = now
    payload["exp"] = now + expires_delta_seconds

    header_bytes = json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    encoded_header = _b64encode_url(header_bytes)
    encoded_payload = _b64encode_url(payload_bytes)

    signing_input = f"{encoded_header}.{encoded_payload}".encode("utf-8")
    signature = hmac.new(secret_key, signing_input, hashlib.sha256).digest()
    encoded_sig = _b64encode_url(signature)

    return f"{encoded_header}.{encoded_payload}.{encoded_sig}"


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Validate and decode a JSON Web Token, returning payload dict or None if invalid/expired."""
    if not token or token.count(".") != 2:
        return None
    try:
        secret_key = _signing_key()

        encoded_header, encoded_payload, encoded_sig = token.split(".")
        signing_input = f"{encoded_header}.{encoded_payload}".encode("utf-8")
        expected_sig = hmac.new(secret_key, signing_input, hashlib.sha256).digest()
        provided_sig = _b64decode_url(encoded_sig)

        if not secrets.compare_digest(expected_sig, provided_sig):
            return None

        payload_bytes = _b64decode_url(encoded_payload)
        payload = json.loads(payload_bytes.decode("utf-8"))

        # Verify expiration
        exp = payload.get("exp")
        if exp and int(time.time()) > exp:
            return None

        return payload
    except Exception:
        return None
