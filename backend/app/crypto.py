"""Field-level Fernet encryption for sensitive Report columns (description, contact)."""
import os
from cryptography.fernet import Fernet
from sqlalchemy.types import Text, TypeDecorator

_PREFIX = "fernet:"


def get_fernet() -> Fernet | None:
    """Return a Fernet instance if FIELD_ENCRYPTION_KEY is set, else None in dev.

    Raises RuntimeError if the key is invalid, or if missing in production.
    """
    key = os.getenv("FIELD_ENCRYPTION_KEY", "").strip()
    if not key:
        from .config import is_production

        if is_production():
            raise RuntimeError("ENV=production requires FIELD_ENCRYPTION_KEY")
        return None
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError("Invalid FIELD_ENCRYPTION_KEY (must be a 32-byte url-safe base64 Fernet key)") from exc


def validate_encryption_key() -> None:
    """Validate FIELD_ENCRYPTION_KEY in production (called at startup)."""
    f = get_fernet()
    if f is None:
        raise RuntimeError("ENV=production requires FIELD_ENCRYPTION_KEY")


class EncryptedText(TypeDecorator):
    """SQLAlchemy TypeDecorator: Fernet-encrypt on write, decrypt on read.

    Legacy plaintext rows (without the ``fernet:`` prefix) are returned as-is
    so existing unencrypted demo/migration rows remain readable.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return value
        f = get_fernet()
        if f is None:
            return value
        token = f.encrypt(value.encode("utf-8")).decode("ascii")
        return f"{_PREFIX}{token}"

    def process_result_value(self, value, dialect):
        if value is None or value == "":
            return value
        if not isinstance(value, str) or not value.startswith(_PREFIX):
            return value
        f = get_fernet()
        if f is None:
            raise RuntimeError("Encrypted row found but FIELD_ENCRYPTION_KEY is not set")
        token = value[len(_PREFIX) :].encode("ascii")
        return f.decrypt(token).decode("utf-8")
