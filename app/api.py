from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import create_access_token, hash_password, require_roles, verify_password
from app.core.database import get_session
from app.models import AlertType, CRMLeadHistory, Customer, LeadStatus, SubsidyClaim, User, UserRole
from app.schemas import (
    CRMLogCreate,
    CRMLogResponse,
    ClaimStatusResponse,
    ClaimStatusUpdate,
    DashboardMatrix,
    ErrorResponse,
    InteractionAnalysis,
    InteractionAnalysisRequest,
    PaymentSyncResult,
    TallyPaymentSync,
    TokenResponse,
    UserCreate,
    UserResponse,
)
from app.services.dashboard import build_dashboard_matrix
from app.services.ai_analytics import (
    AIAnalyticsUnavailable,
    analyze_interaction,
    notes_require_follow_up,
)
from app.services.tally import sync_payment
from app.services.workflows import WorkflowService

router = APIRouter(prefix="/api/v1")


@router.post(
    "/auth/token",
    response_model=TokenResponse,
    summary="Issue an OAuth2 access token",
    description="Authenticates an active user and returns a short-lived JWT containing their role.",
    responses={
        200: {"description": "Authentication succeeded."},
        401: {"model": ErrorResponse, "description": "Incorrect credentials or inactive account."},
        422: {"model": ErrorResponse, "description": "The OAuth2 form payload is invalid."},
    },
)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    user = await session.scalar(select(User).where(User.username == form.username))
    if (
        user is None
        or not user.is_active
        or not verify_password(form.password, user.hashed_password)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user), role=user.role)


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an API user",
    description="Creates an ADMIN, EMPLOYEE, or SYSTEM account. Only administrators may call this route.",
    responses={
        201: {"description": "User created."},
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {"model": ErrorResponse, "description": "The caller is not an administrator."},
        409: {"model": ErrorResponse, "description": "The username already exists."},
        422: {
            "model": ErrorResponse,
            "description": "Username, password, or role validation failed.",
        },
    },
)
async def create_user(
    payload: UserCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
) -> UserResponse:
    if await session.scalar(select(User.id).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return UserResponse(
        id=str(user.id), username=user.username, role=user.role, is_active=user.is_active
    )


@router.get(
    "/dashboard/matrix",
    response_model=DashboardMatrix,
    summary="Get the unified customer lifecycle matrix",
    description=(
        "Returns one customer per row with the latest CRM state, active loan, active subsidy, "
        "and exactly ten claim blocks. Optional filters are applied to the computed active records."
    ),
    responses={
        200: {"description": "Filtered dashboard matrix."},
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {"model": ErrorResponse, "description": "SYSTEM accounts cannot view the dashboard."},
        422: {
            "model": ErrorResponse,
            "description": "A query parameter has an invalid enum value.",
        },
    },
)
async def dashboard_matrix(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.EMPLOYEE))],
    policy_year: Annotated[
        str | None,
        Query(pattern="^(2015|2020|2022|2026)$", description="Active subsidy policy year."),
    ] = None,
    lead_status: Annotated[
        LeadStatus | None,
        Query(description="Latest CRM lead status."),
    ] = None,
    alert_flag: Annotated[
        AlertType | None,
        Query(description="Only rows containing this persisted alert flag."),
    ] = None,
) -> DashboardMatrix:
    return await build_dashboard_matrix(session, policy_year, lead_status, alert_flag)


@router.post(
    "/crm/analyze-interaction",
    response_model=InteractionAnalysis,
    summary="Analyze a CRM interaction with Gemini",
    description=(
        "Uses gemini-2.5-flash structured output to classify sentiment, identify operational "
        "roadblocks, recommend a lead status, and flag callback or dropped-call follow-up obligations."
    ),
    responses={
        200: {"description": "Structured interaction assessment."},
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {"model": ErrorResponse, "description": "SYSTEM accounts cannot analyze CRM notes."},
        422: {"model": ErrorResponse, "description": "Interaction notes failed validation."},
        503: {
            "model": ErrorResponse,
            "description": "Gemini is unconfigured or temporarily unavailable.",
        },
    },
)
async def analyze_crm_interaction(
    payload: InteractionAnalysisRequest,
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.EMPLOYEE))],
) -> InteractionAnalysis:
    try:
        return await analyze_interaction(payload.recent_interaction_notes)
    except AIAnalyticsUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post(
    "/crm/logs",
    response_model=CRMLogResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a CRM interaction",
    description=(
        "Appends an immutable lead-history entry. CALL_CUT, NO_RESPONSE, and LINE_BUSY require "
        "a timezone-aware future next_follow_up_date; otherwise the write is rejected."
    ),
    responses={
        201: {"description": "CRM interaction recorded."},
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {"model": ErrorResponse, "description": "SYSTEM accounts cannot create CRM records."},
        404: {"model": ErrorResponse, "description": "The customer does not exist."},
        422: {
            "model": ErrorResponse,
            "description": "Payload validation failed or mandatory future follow-up is missing.",
        },
    },
)
async def create_crm_log(
    payload: CRMLogCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.EMPLOYEE))],
) -> CRMLogResponse:
    try:
        customer_id = UUID(payload.customer_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="customer_id must be a valid UUID") from exc
    if not await session.scalar(select(Customer.id).where(Customer.id == customer_id)):
        raise HTTPException(status_code=404, detail="Customer not found")
    ai_requires_follow_up = notes_require_follow_up(payload.interaction_notes)
    try:
        ai_requires_follow_up = (
            ai_requires_follow_up
            or (await analyze_interaction(payload.interaction_notes)).requires_follow_up
        )
    except AIAnalyticsUnavailable:
        pass
    if ai_requires_follow_up:
        WorkflowService.validate_required_follow_up(payload.next_follow_up_date)
    entry = CRMLeadHistory(
        customer_id=customer_id,
        lead_status=payload.lead_status,
        interaction_notes=payload.interaction_notes,
        next_follow_up_date=payload.next_follow_up_date,
        updated_by_user_id=str(user.id),
    )
    await WorkflowService.add_lead_history(session, entry)
    await session.commit()
    await session.refresh(entry)
    return CRMLogResponse(
        id=str(entry.id),
        customer_id=str(entry.customer_id),
        lead_status=entry.lead_status,
        interaction_notes=entry.interaction_notes,
        next_follow_up_date=entry.next_follow_up_date,
        updated_by_user_id=entry.updated_by_user_id,
        created_at=entry.created_at,
    )


@router.patch(
    "/claims/{claim_id}/status",
    response_model=ClaimStatusResponse,
    summary="Transition a subsidy claim",
    description=(
        "Changes a claim status under the ten-claim dependency lock. For sequence N > 1, DUE, "
        "SUBMITTED_TO_GOVT, or APPROVED is allowed only when sequence N-1 is APPROVED or PAID_FULL."
    ),
    responses={
        200: {"description": "Claim status transitioned and downstream automation applied."},
        400: {
            "model": ErrorResponse,
            "description": "The previous claim has not reached APPROVED or PAID_FULL.",
        },
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {
            "model": ErrorResponse,
            "description": "SYSTEM accounts cannot manually transition claims.",
        },
        404: {"model": ErrorResponse, "description": "The claim does not exist."},
        409: {
            "model": ErrorResponse,
            "description": "The application is frozen after a rejection.",
        },
        422: {
            "model": ErrorResponse,
            "description": "The claim UUID or requested status is invalid.",
        },
    },
)
async def update_claim_status(
    claim_id: UUID,
    payload: ClaimStatusUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.EMPLOYEE))],
) -> ClaimStatusResponse:
    claim = await session.scalar(
        select(SubsidyClaim).where(SubsidyClaim.id == claim_id).with_for_update()
    )
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    await WorkflowService.transition_claim(session, claim, payload.status)
    await session.commit()
    return ClaimStatusResponse(
        id=str(claim.id),
        application_id=str(claim.application_id),
        claim_sequence=claim.claim_sequence,
        status=claim.status,
        alert_created=payload.status.value in {"APPROVED", "PAID_FULL", "REJECTED"},
    )


@router.post(
    "/integrations/tally/sync-payment",
    response_model=PaymentSyncResult,
    summary="Synchronize a cleared Tally payment",
    description=(
        "Applies a cleared voucher to a claim, derives PAID_PARTIAL or PAID_FULL, recalculates the "
        "application total, and persists a financial shortfall alert when amounts differ."
    ),
    responses={
        200: {"description": "Payment synchronized transactionally."},
        401: {"model": ErrorResponse, "description": "A bearer token is missing or invalid."},
        403: {
            "model": ErrorResponse,
            "description": "EMPLOYEE accounts cannot access Tally integration.",
        },
        404: {
            "model": ErrorResponse,
            "description": "The DIAC application or claim does not exist.",
        },
        409: {"model": ErrorResponse, "description": "Claim automation is frozen after rejection."},
        422: {"model": ErrorResponse, "description": "The payment payload failed validation."},
    },
)
async def tally_payment(
    payload: TallyPaymentSync,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.SYSTEM))],
) -> PaymentSyncResult:
    return await sync_payment(session, payload)
