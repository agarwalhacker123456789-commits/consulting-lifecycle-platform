from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models import LeadStatus
from app.services.workflows import WorkflowService, calculate_expected_subsidy


def test_subsidy_rate_cutover() -> None:
    assert calculate_expected_subsidy(
        Decimal("1000"), datetime(2026, 5, 31, tzinfo=timezone.utc)
    ) == Decimal("100.00")
    assert calculate_expected_subsidy(
        Decimal("1000"), datetime(2026, 6, 1, tzinfo=timezone.utc)
    ) == Decimal("250.00")


def test_non_definitive_lead_requires_future_follow_up() -> None:
    with pytest.raises(HTTPException) as exc:
        WorkflowService.validate_crm_follow_up(LeadStatus.NO_RESPONSE, None)
    assert exc.value.status_code == 422
    WorkflowService.validate_crm_follow_up(
        LeadStatus.CALL_CUT, datetime.now(timezone.utc) + timedelta(days=1)
    )


def test_definitive_lead_needs_no_follow_up() -> None:
    WorkflowService.validate_crm_follow_up(LeadStatus.LEAD_CLOSED, None)
