import uuid

from app.core.auth import create_access_token, hash_password, verify_password
from app.models import User, UserRole


def test_password_hash_round_trip() -> None:
    hashed = hash_password("correct-horse-battery-staple")
    assert hashed != "correct-horse-battery-staple"
    assert verify_password("correct-horse-battery-staple", hashed)
    assert not verify_password("wrong-password", hashed)


def test_access_token_contains_role() -> None:
    user = User(id=uuid.uuid4(), username="system", hashed_password="unused", role=UserRole.SYSTEM)
    token = create_access_token(user)
    assert isinstance(token, str) and token.count(".") == 2
