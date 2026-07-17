import asyncio
from datetime import date, datetime, timedelta, timezone

from celery import Celery
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.core.database import SessionFactory
from app.models import (
    AlertType,
    ApplicationStatus,
    ClaimStatus,
    InternalAlert,
    SubsidyApplication,
    SubsidyClaim,
)
from app.services.ai_analytics import AIAnalyticsUnavailable, draft_delay_recommendation

settings = get_settings()
celery = Celery("consulting", broker=settings.redis_url, backend=settings.redis_url)
celery.conf.beat_schedule = {
    "daily-process-alerts": {"task": "app.tasks.scan_delayed_processes", "schedule": 86400.0}
}


async def _scan() -> dict[str, int]:
    now = datetime.now(timezone.utc)
    today = date.today()
    counts = {"stagnant": 0, "department_delay": 0, "financial_shortfall": 0}
    async with SessionFactory() as session:
        applications = (
            await session.scalars(
                select(SubsidyApplication).where(
                    SubsidyApplication.updated_at < now - timedelta(days=60),
                    SubsidyApplication.global_status != ApplicationStatus.ARCHIVED,
                )
            )
        ).all()
        for item in applications:
            result = await session.execute(
                insert(InternalAlert)
                .values(
                    alert_type=AlertType.STAGNANT_CASE_ALERT,
                    entity_type="subsidy_application",
                    entity_id=item.id,
                    details="No update for more than 60 days",
                )
                .on_conflict_do_nothing(constraint="uq_active_alert_entity")
            )
            counts["stagnant"] += result.rowcount
        delayed_rows = (
            await session.execute(
                select(SubsidyClaim, SubsidyApplication)
                .join(SubsidyApplication, SubsidyApplication.id == SubsidyClaim.application_id)
                .where(
                    SubsidyClaim.status == ClaimStatus.SUBMITTED_TO_GOVT,
                    SubsidyClaim.submitted_date < today - timedelta(days=100),
                )
            )
        ).all()
        for item, application in delayed_rows:
            days_waiting = (today - item.submitted_date).days
            try:
                recommendation = await draft_delay_recommendation(
                    application.diac_application_number,
                    item.claim_sequence,
                    days_waiting,
                    item.expected_claim_amount,
                )
            except AIAnalyticsUnavailable as exc:
                recommendation = f"AI recommendation unavailable: {exc}"
            result = await session.execute(
                insert(InternalAlert)
                .values(
                    alert_type=AlertType.DIAC_GOVERNMENT_DELAY_ALERT,
                    entity_type="subsidy_claim",
                    entity_id=item.id,
                    details=(
                        f"Submitted {days_waiting} days ago. Recommendation: {recommendation}"
                    ),
                )
                .on_conflict_do_nothing(constraint="uq_active_alert_entity")
            )
            counts["department_delay"] += result.rowcount
        variances = (
            await session.scalars(
                select(SubsidyClaim).where(
                    SubsidyClaim.status == ClaimStatus.PAID_FULL,
                    SubsidyClaim.received_claim_amount != SubsidyClaim.expected_claim_amount,
                )
            )
        ).all()
        for item in variances:
            result = await session.execute(
                insert(InternalAlert)
                .values(
                    alert_type=AlertType.FINANCIAL_SHORTFALL_ALERT,
                    entity_type="subsidy_claim",
                    entity_id=item.id,
                    details=f"Expected {item.expected_claim_amount}; received {item.received_claim_amount}",
                )
                .on_conflict_do_nothing(constraint="uq_active_alert_entity")
            )
            counts["financial_shortfall"] += result.rowcount
        await session.commit()
        return counts


@celery.task(name="app.tasks.scan_delayed_processes")
def scan_delayed_processes() -> dict[str, int]:
    return asyncio.run(_scan())
