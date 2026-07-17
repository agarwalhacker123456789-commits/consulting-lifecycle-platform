import pytest
from pydantic import ValidationError

from app.config import Environment, Settings, normalize_database_url


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("postgres://user:pass@host/db", "postgresql+asyncpg://user:pass@host/db"),
        ("postgresql://user:pass@host/db", "postgresql+asyncpg://user:pass@host/db"),
        ("postgresql+asyncpg://user:pass@host/db", "postgresql+asyncpg://user:pass@host/db"),
    ],
)
def test_cloud_database_urls_are_normalized(source: str, expected: str) -> None:
    assert normalize_database_url(source) == expected


def test_production_requires_external_secrets() -> None:
    with pytest.raises(ValidationError, match="Missing required production variables"):
        Settings(env=Environment.PRODUCTION, _env_file=None)


def test_complete_production_configuration_is_accepted() -> None:
    settings = Settings(
        env=Environment.PRODUCTION,
        database_url="postgres://user:pass@db.example.com/app",
        gemini_api_key="gemini-secret",
        field_encryption_key="TnYkHL4pVmxDEQu0g0ctcS9OsdgyyMOnsS0vF4snOqo=",
        jwt_secret_key="a-long-random-production-jwt-secret",
        _env_file=None,
    )
    assert settings.database_url.startswith("postgresql+asyncpg://")
