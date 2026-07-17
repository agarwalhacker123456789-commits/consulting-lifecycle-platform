from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    AlertType,
    ApplicationStatus,
    ClaimStatus,
    Customer,
    InternalAlert,
    LeadStatus,
    LoanStatus,
    SubsidyApplication,
)
from app.schemas import (
    DashboardClaim,
    DashboardLoan,
    DashboardMatrix,
    DashboardRow,
    DashboardSubsidy,
)


def claim_color(status: ClaimStatus, has_delay_alert: bool = False) -> str:
    if has_delay_alert or status == ClaimStatus.REJECTED:
        return "crimson"
    if status in {ClaimStatus.PAID_FULL, ClaimStatus.PAID_PARTIAL}:
        return "emerald"
    if status in {ClaimStatus.DUE, ClaimStatus.SUBMITTED_TO_GOVT, ClaimStatus.APPROVED}:
        return "amber"
    return "slate"


async def build_dashboard_matrix(
    session: AsyncSession,
    policy_year: str | None = None,
    lead_status: LeadStatus | None = None,
    alert_flag: AlertType | None = None,
) -> DashboardMatrix:
    alert_rows = (
        await session.execute(select(InternalAlert.alert_type, InternalAlert.entity_id))
    ).all()
    alert_map: dict[object, set[AlertType]] = {}
    for alert_type, entity_id in alert_rows:
        alert_map.setdefault(entity_id, set()).add(alert_type)
    red_alerts = {
        entity_id
        for entity_id, types in alert_map.items()
        if types & {AlertType.STAGNANT_CASE_ALERT, AlertType.DIAC_GOVERNMENT_DELAY_ALERT}
    }
    customers = (
        (
            await session.scalars(
                select(Customer)
                .options(
                    selectinload(Customer.lead_history),
                    selectinload(Customer.loans),
                    selectinload(Customer.subsidy_applications).selectinload(
                        SubsidyApplication.claims
                    ),
                )
                .order_by(Customer.name)
            )
        )
        .unique()
        .all()
    )
    rows: list[DashboardRow] = []
    for customer in customers:
        lead = max(customer.lead_history, key=lambda item: item.created_at, default=None)
        loan_candidates = [
            item
            for item in customer.loans
            if item.status not in {LoanStatus.CLOSED, LoanStatus.REJECTED}
        ]
        loan = max(loan_candidates, key=lambda item: item.updated_at, default=None)
        subsidy_candidates = [
            item
            for item in customer.subsidy_applications
            if item.global_status != ApplicationStatus.ARCHIVED
        ]
        subsidy = max(subsidy_candidates, key=lambda item: item.updated_at, default=None)
        if policy_year and (subsidy is None or subsidy.policy_year.value != policy_year):
            continue
        if lead_status and (lead is None or lead.lead_status != lead_status):
            continue
        row_entity_ids = {subsidy.id} if subsidy else set()
        if subsidy:
            row_entity_ids.update(claim.id for claim in subsidy.claims)
        if alert_flag and not any(
            alert_flag in alert_map.get(entity_id, set()) for entity_id in row_entity_ids
        ):
            continue
        existing_claims = (
            {claim.claim_sequence: claim for claim in subsidy.claims} if subsidy else {}
        )
        claims = []
        for sequence in range(1, 11):
            claim = existing_claims.get(sequence)
            claim_status = claim.status if claim else ClaimStatus.LOCKED
            claims.append(
                DashboardClaim(
                    sequence=sequence,
                    status=claim_status,
                    color=claim_color(
                        claim_status,
                        bool(
                            claim and (claim.id in red_alerts or claim.application_id in red_alerts)
                        ),
                    ),
                    expected_amount=claim.expected_claim_amount if claim else Decimal("0.00"),
                    received_amount=claim.received_claim_amount if claim else Decimal("0.00"),
                    submitted_date=claim.submitted_date if claim else None,
                )
            )
        rows.append(
            DashboardRow(
                customer_id=str(customer.id),
                customer_name=customer.name,
                phone_number=customer.phone_number,
                crm_status=lead.lead_status.value if lead else None,
                next_follow_up_date=lead.next_follow_up_date if lead else None,
                active_loan=DashboardLoan(
                    id=str(loan.id),
                    bank_name=loan.bank_name,
                    status=loan.status.value,
                    requested_amount=loan.requested_amount,
                    disbursed_amount=loan.disbursed_amount,
                )
                if loan
                else None,
                active_subsidy=DashboardSubsidy(
                    id=str(subsidy.id),
                    diac_application_number=subsidy.diac_application_number,
                    policy_year=subsidy.policy_year.value,
                    policy_type=subsidy.policy_type.value,
                    global_status=subsidy.global_status.value,
                    file_location=subsidy.file_location.value,
                )
                if subsidy
                else None,
                claims=claims,
            )
        )
    return DashboardMatrix(generated_at=datetime.now(timezone.utc), rows=rows)
