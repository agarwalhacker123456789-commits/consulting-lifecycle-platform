from cryptography.fernet import Fernet
from sqlalchemy.types import LargeBinary, TypeDecorator

from app.config import get_settings


class EncryptedString(TypeDecorator[bytes]):
    """Transparent Fernet encryption; ciphertext alone is stored in PostgreSQL."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: object) -> bytes | None:
        if value is None:
            return None
        return Fernet(get_settings().field_encryption_key.encode()).encrypt(value.encode())  # type: ignore[union-attr]

    def process_result_value(self, value: bytes | None, dialect: object) -> str | None:
        if value is None:
            return None
        return Fernet(get_settings().field_encryption_key.encode()).decrypt(value).decode()  # type: ignore[union-attr]
