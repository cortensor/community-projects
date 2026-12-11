"""Ed25519 signing helpers. Keys are stored as base64 of the raw 32 bytes, one line."""
from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_RAW = dict(encoding=serialization.Encoding.Raw)


def generate_keypair() -> tuple[bytes, bytes]:
    """Return (private_raw_32, public_raw_32)."""
    key = Ed25519PrivateKey.generate()
    private_raw = key.private_bytes(**_RAW, format=serialization.PrivateFormat.Raw,
                                    encryption_algorithm=serialization.NoEncryption())
    return private_raw, public_from_private(private_raw)


def public_from_private(private_raw: bytes) -> bytes:
    key = Ed25519PrivateKey.from_private_bytes(private_raw)
    return key.public_key().public_bytes(**_RAW, format=serialization.PublicFormat.Raw)


def sign(private_raw: bytes, message: bytes) -> bytes:
    return Ed25519PrivateKey.from_private_bytes(private_raw).sign(message)


def verify_signature(public_raw: bytes, message: bytes, signature: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(signature, message)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False
    except Exception:  # any other failure also means "not verified"
        return False


def _create_exclusive(path: Path, data: bytes, mode: int) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def write_keypair(out_dir: Path, name: str = "hallmarked") -> tuple[Path, Path]:
    """Write <name>.key (mode 0600) and <name>.pub; never overwrites either."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    key_path, pub_path = out_dir / f"{name}.key", out_dir / f"{name}.pub"
    for p in (key_path, pub_path):
        if os.path.lexists(p):
            raise FileExistsError(str(p))
    private_raw, public_raw = generate_keypair()
    _create_exclusive(key_path, base64.b64encode(private_raw) + b"\n", 0o600)
    try:
        _create_exclusive(pub_path, base64.b64encode(public_raw) + b"\n", 0o644)
    except BaseException:
        key_path.unlink(missing_ok=True)
        raise
    return key_path, pub_path


def load_key(path: Path) -> bytes:
    """Read a base64 key file and return the 32 raw bytes; ValueError if malformed."""
    try:
        raw = base64.b64decode(Path(path).read_text(encoding="ascii").strip(), validate=True)
    except (binascii.Error, UnicodeDecodeError) as e:
        raise ValueError(f"{path}: not a base64 key file") from e
    if len(raw) != 32:
        raise ValueError(f"{path}: key is {len(raw)} bytes, expected 32")
    return raw
