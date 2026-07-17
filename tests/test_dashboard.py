import pytest

from app.models import ClaimStatus
from app.services.dashboard import claim_color


@pytest.mark.parametrize(
    ("status", "color"),
    [
        (ClaimStatus.PAID_FULL, "emerald"),
        (ClaimStatus.PAID_PARTIAL, "emerald"),
        (ClaimStatus.DUE, "amber"),
        (ClaimStatus.SUBMITTED_TO_GOVT, "amber"),
        (ClaimStatus.LOCKED, "slate"),
        (ClaimStatus.REJECTED, "crimson"),
    ],
)
def test_claim_colors(status: ClaimStatus, color: str) -> None:
    assert claim_color(status) == color


def test_alert_overrides_claim_color() -> None:
    assert claim_color(ClaimStatus.PAID_FULL, has_delay_alert=True) == "crimson"
