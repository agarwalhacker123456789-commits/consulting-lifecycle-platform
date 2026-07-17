from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AlertType,
    ClaimStatus,
    CRMLeadHistory,
    FileLocation,
    InternalAlert,
    LeadStatus,
    SubsidyApplication,
    SubsidyClaim,
)


FOLLOW_UP_REQUIRED = {LeadStatus.CALL_CUT, LeadStatus.NO_RESPONSE, LeadStatus.LINE_BUSY}
GATED_CLAIM_STATES = {ClaimStatus.DUE, ClaimStatus.SUBMITTED_TO_GOVT, ClaimStatus.APPROVED}


def calculate_expected_subsidy(base_amount: Decimal, creation_date: datetime) -> Decimal:
    cutoff = datetime(2026, 6, 1, tzinfo=timezone.utc)
    aware_date = (
        creation_date if creation_date.tzinfo else creation_date.replace(tzinfo=timezone.utc)
    )
    rate = Decimal("0.25") if aware_date >= cutoff else Decimal("0.10")
    return (base_amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class WorkflowService:
    @staticmethod
    def validate_required_follow_up(next_follow_up_date: datetime | None) -> None:
        now = datetime.now(timezone.utc)
        if (
            next_follow_up_date is None
            or next_follow_up_date.tzinfo is None
            or next_follow_up_date.utcoffset() is None
            or next_follow_up_date <= now
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="AI-detected callback or dropped call requires a future next_follow_up_date",
            )

    @staticmethod
    def validate_crm_follow_up(
        lead_status: LeadStatus, next_follow_up_date: datetime | None
    ) -> None:
        if lead_status in FOLLOW_UP_REQUIRED:
            WorkflowService.validate_required_follow_up(next_follow_up_date)

    @classmethod
    async def add_lead_history(cls, session: AsyncSession, entry: CRMLeadHistory) -> CRMLeadHistory:
        cls.validate_crm_follow_up(entry.lead_status, entry.next_follow_up_date)
        session.add(entry)
        await session.flush()
        return entry

    @classmethod
    async def transition_claim(
        cls, session: AsyncSession, claim: SubsidyClaim, target: ClaimStatus
    ) -> SubsidyClaim:
        application = await session.scalar(
            select(SubsidyApplication)
            .where(SubsidyApplication.id == claim.application_id)
            .with_for_update()
        )
        if application is None:
            raise HTTPException(404, "Subsidy application not found")
        if application.automation_frozen and target != ClaimStatus.REJECTED:
            raise HTTPException(409, "Claim automation is frozen following a rejection")
        if claim.claim_sequence > 1 and target in GATED_CLAIM_STATES:
            previous = await session.scalar(
                select(SubsidyClaim)
                .where(
                    SubsidyClaim.application_id == claim.application_id,
                    SubsidyClaim.claim_sequence == claim.claim_sequence - 1,
                )
                .with_for_update()
            )
            if previous is None or previous.status not in {
                ClaimStatus.APPROVED,
                ClaimStatus.PAID_FULL,
            }:
                raise HTTPException(
                    status_code=400,
                    detail="Claim sequence is locked: the previous claim must be APPROVED or PAID_FULL",
                )
        claim.status = target
        if target == ClaimStatus.REJECTED:
            application.file_location = FileLocation.REJECTION_DESK
            application.automation_frozen = True
        elif target == ClaimStatus.APPROVED:
            next_claim = await session.scalar(
                select(SubsidyClaim)
                .where(
                    SubsidyClaim.application_id == claim.application_id,
                    SubsidyClaim.claim_sequence == claim.claim_sequence + 1,
                )
                .with_for_update()
            )
            if next_claim and next_claim.status == ClaimStatus.LOCKED:
                next_claim.status = ClaimStatus.DUE
                session.add(
                    InternalAlert(
                        alert_type=AlertType.CLAIM_UNLOCKED,
                        entity_type="subsidy_claim",
                        entity_id=next_claim.id,
                        details=f"Claim {next_claim.claim_sequence} is now due",
                    )
                )
        if (
            target == ClaimStatus.PAID_FULL
            and claim.received_claim_amount != claim.expected_claim_amount
        ):
            await session.execute(
                insert(InternalAlert)
                .values(
                    alert_type=AlertType.FINANCIAL_SHORTFALL_ALERT,
                    entity_type="subsidy_claim",
                    entity_id=claim.id,
                    details=f"Expected {claim.expected_claim_amount}; received {claim.received_claim_amount}",
                )
                .on_conflict_do_nothing(constraint="uq_active_alert_entity")
            )
        await session.flush()
        return claim
