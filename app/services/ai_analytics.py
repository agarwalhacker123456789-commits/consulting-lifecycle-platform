import re
from decimal import Decimal

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.config import gemini_api_key
from app.schemas import InteractionAnalysis

MODEL_NAME = "gemini-2.5-flash"
CALLBACK_PATTERN = re.compile(
    r"\b(call\s*(me\s*)?back|callback|call\s+later|dropped?\s+(the\s+)?call|"
    r"call\s+(got\s+)?cut|disconnected|line\s+(was\s+)?cut)\b",
    re.IGNORECASE,
)


class AIAnalyticsUnavailable(RuntimeError):
    """Raised when Gemini is unconfigured or cannot provide a valid response."""


def notes_require_follow_up(notes: str) -> bool:
    """Deterministic safety net; AI availability never weakens the callback guardrail."""
    return CALLBACK_PATTERN.search(notes) is not None


def _api_key() -> str:
    api_key = gemini_api_key()
    if not api_key:
        raise AIAnalyticsUnavailable("GEMINI_API_KEY is not configured")
    return api_key


async def analyze_interaction(notes: str) -> InteractionAnalysis:
    prompt = (
        "Analyze these CRM interaction notes. Determine sentiment, concise operational roadblocks, "
        "the most appropriate CRM lead status, and whether the customer requested a callback or the "
        "call dropped/cut/disconnected. Set requires_follow_up=true for either condition. Do not add "
        f"facts not present in the notes.\n\nInteraction notes:\n{notes}"
    )
    try:
        async with genai.Client(api_key=_api_key()).aio as client:
            response = await client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0,
                    response_mime_type="application/json",
                    response_schema=InteractionAnalysis,
                ),
            )
    except (errors.APIError, ValueError, OSError) as exc:
        raise AIAnalyticsUnavailable("Gemini interaction analysis failed") from exc
    try:
        if isinstance(response.parsed, InteractionAnalysis):
            result = response.parsed
        elif response.text:
            result = InteractionAnalysis.model_validate_json(response.text)
        else:
            raise AIAnalyticsUnavailable("Gemini returned no structured analysis")
    except ValidationError as exc:
        raise AIAnalyticsUnavailable("Gemini returned invalid structured analysis") from exc
    if notes_require_follow_up(notes):
        result.requires_follow_up = True
        result.follow_up_reason = (
            result.follow_up_reason or "Callback or dropped-call language detected"
        )
    return result


async def draft_delay_recommendation(
    application_number: str | None,
    claim_sequence: int,
    days_waiting: int,
    expected_amount: Decimal,
) -> str:
    prompt = (
        "Draft a two-sentence internal operational recommendation for a government subsidy claim "
        "that has exceeded the department response SLA. Be factual, concise, and recommend the next "
        "escalation/document-check action. Do not invent contact names. "
        f"Application: {application_number or 'not assigned'}; claim sequence: {claim_sequence}; "
        f"days waiting: {days_waiting}; expected amount: {expected_amount}."
    )
    try:
        async with genai.Client(api_key=_api_key()).aio as client:
            response = await client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=180),
            )
    except (errors.APIError, ValueError, OSError) as exc:
        raise AIAnalyticsUnavailable("Gemini delay recommendation failed") from exc
    if not response.text:
        raise AIAnalyticsUnavailable("Gemini returned no delay recommendation")
    return response.text.strip()
