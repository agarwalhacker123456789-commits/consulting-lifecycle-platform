import base64
import hashlib
import os
import secrets
from enum import Enum
from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"


class Settings(BaseSettings):
    env: Environment = Environment.DEVELOPMENT
    database_url: str | None = None
    gemini_api_key: str | None = None
    redis_url: str = "redis://localhost:6379/0"
    field_encryption_key: str | None = None
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    port: int = 8000
    web_concurrency: int = 2

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    @model_validator(mode="after")
    def validate_environment(self) -> "Settings":
        if self.env == Environment.PRODUCTION:
            missing = [
                name
                for name, value in {
                    "DATABASE_URL": self.database_url,
                    "GEMINI_API_KEY": self.gemini_api_key,
                    "FIELD_ENCRYPTION_KEY": self.field_encryption_key,
                    "JWT_SECRET_KEY": self.jwt_secret_key,
                }.items()
                if not value
            ]
            if missing:
                raise ValueError(f"Missing required production variables: {', '.join(missing)}")
        else:
            self.database_url = self.database_url or (
                "postgresql+asyncpg://postgres:postgres@localhost:5432/consulting"
            )
            self.field_encryption_key = self.field_encryption_key or Fernet.generate_key().decode()
            self.jwt_secret_key = self.jwt_secret_key or secrets.token_urlsafe(48)

        if self.database_url:
            self.database_url = normalize_database_url(self.database_url)
        if self.field_encryption_key:
            self.field_encryption_key = normalize_fernet_key(self.field_encryption_key)
        return self


def normalize_database_url(url: str) -> str:
    """Convert common cloud PostgreSQL URLs to SQLAlchemy's asyncpg dialect."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def normalize_fernet_key(secret: str) -> str:
    """Accept a Fernet key or deterministically derive one from a strong platform secret."""
    try:
        Fernet(secret.encode())
        return secret
    except (ValueError, TypeError):
        return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).decode()


@lru_cache
def get_settings() -> Settings:
    # BaseSettings reads os.environ, including DATABASE_URL, GEMINI_API_KEY, ENV, and PORT.
    return Settings()


def gemini_api_key() -> str | None:
    """Explicit environment lookup used by the Gemini integration."""
    return os.environ.get("GEMINI_API_KEY") or get_settings().gemini_api_key
