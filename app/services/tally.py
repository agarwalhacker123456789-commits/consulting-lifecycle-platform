from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ClaimStatus, SubsidyApplication, SubsidyClaim
from app.schemas import PaymentSyncResult, TallyPaymentSync
from app.services.workflows import WorkflowService


async def sync_payment(session: AsyncSession, payload: TallyPaymentSync) -> PaymentSyncResult:
    application = await session.scalar(
        select(SubsidyApplication)
        .where(SubsidyApplication.diac_application_number == payload.diac_application_number)
        .with_for_update()
    )
    if application is None:
        raise HTTPException(404, "DIAC application not found")
    claim = await session.scalar(
        select(SubsidyClaim)
        .where(
            SubsidyClaim.application_id == application.id,
            SubsidyClaim.claim_sequence == payload.claim_sequence,
        )
        .with_for_update()
    )
    if claim is None:
        raise HTTPException(404, "Claim not found")
    claim.received_claim_amount = payload.voucher_amount
    claim.payment_received_date = payload.clearance_date
    target = (
        ClaimStatus.PAID_FULL
        if payload.voucher_amount >= claim.expected_claim_amount
        else ClaimStatus.PAID_PARTIAL
    )
    await WorkflowService.transition_claim(session, claim, target)
    total = await session.scalar(
        select(func.coalesce(func.sum(SubsidyClaim.received_claim_amount), 0)).where(
            SubsidyClaim.application_id == application.id
        )
    )
    application.actual_total_received_amount = Decimal(total)
    await session.commit()
    return PaymentSyncResult(
        claim_id=str(claim.id),
        status=claim.status.value,
        received_claim_amount=claim.received_claim_amount,
        application_total_received=application.actual_total_received_amount,
    )
