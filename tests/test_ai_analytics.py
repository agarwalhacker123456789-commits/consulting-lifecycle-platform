import pytest

from app.services.ai_analytics import (
    AIAnalyticsUnavailable,
    analyze_interaction,
    notes_require_follow_up,
)


@pytest.mark.parametrize(
    "notes",
    [
        "Customer asked me to call back tomorrow.",
        "The call got cut while discussing documents.",
        "Line disconnected before confirmation.",
    ],
)
def test_callback_language_is_detected(notes: str) -> None:
    assert notes_require_follow_up(notes)


def test_normal_notes_do_not_trigger_callback_guard() -> None:
    assert not notes_require_follow_up("Customer submitted all requested documents.")


@pytest.mark.asyncio
async def test_missing_api_key_fails_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(AIAnalyticsUnavailable, match="GEMINI_API_KEY"):
        await analyze_interaction("Customer is interested in the subsidy application.")
