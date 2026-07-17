import asyncio
import uuid

import pytest
from fastapi import HTTPException

from app.core.auth import require_roles
from app.models import User, UserRole


def test_employee_is_forbidden_from_system_dependency() -> None:
    employee = User(
        id=uuid.uuid4(), username="employee", hashed_password="unused", role=UserRole.EMPLOYEE
    )
    dependency = require_roles(UserRole.ADMIN, UserRole.SYSTEM)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dependency(employee))
    assert exc.value.status_code == 403


def test_system_is_allowed_by_system_dependency() -> None:
    system = User(id=uuid.uuid4(), username="tally", hashed_password="unused", role=UserRole.SYSTEM)
    dependency = require_roles(UserRole.ADMIN, UserRole.SYSTEM)
    assert asyncio.run(dependency(system)) is system
