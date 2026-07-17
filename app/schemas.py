import enum
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ClaimStatus, LeadStatus, UserRole


class ErrorResponse(BaseModel):
    detail: str


class HealthResponse(BaseModel):
    status: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=10, max_length=128)
    role: UserRole


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    username: str
    role: UserRole
    is_active: bool


class TallyPaymentSync(BaseModel):
    diac_application_number: str = Field(min_length=1, max_length=100)
    claim_sequence: int = Field(ge=1, le=10)
    voucher_amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    clearance_date: date


class PaymentSyncResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    claim_id: str
    status: str
    received_claim_amount: Decimal
    application_total_received: Decimal


class DashboardClaim(BaseModel):
    sequence: int = Field(ge=1, le=10)
    status: ClaimStatus
    color: str
    expected_amount: Decimal
    received_amount: Decimal
    submitted_date: date | None = None


class DashboardLoan(BaseModel):
    id: str
    bank_name: str
    status: str
    requested_amount: Decimal
    disbursed_amount: Decimal | None


class DashboardSubsidy(BaseModel):
    id: str
    diac_application_number: str | None
    policy_year: str
    policy_type: str
    global_status: str
    file_location: str


class DashboardRow(BaseModel):
    customer_id: str
    customer_name: str
    phone_number: str
    crm_status: str | None
    next_follow_up_date: datetime | None
    active_loan: DashboardLoan | None
    active_subsidy: DashboardSubsidy | None
    claims: list[DashboardClaim]


class DashboardMatrix(BaseModel):
    generated_at: datetime
    rows: list[DashboardRow]


class CRMLogCreate(BaseModel):
    customer_id: str
    lead_status: LeadStatus
    interaction_notes: str = Field(min_length=1)
    next_follow_up_date: datetime | None = None


class Sentiment(str, enum.Enum):
    POSITIVE = "POSITIVE"
    NEUTRAL = "NEUTRAL"
    NEGATIVE = "NEGATIVE"
    MIXED = "MIXED"


class InteractionAnalysisRequest(BaseModel):
    recent_interaction_notes: str = Field(min_length=3, max_length=10000)


class InteractionAnalysis(BaseModel):
    sentiment: Sentiment
    operational_roadblocks: list[str]
    recommended_lead_status: LeadStatus
    requires_follow_up: bool
    follow_up_reason: str | None = None


class CRMLogResponse(BaseModel):
    id: str
    customer_id: str
    lead_status: LeadStatus
    interaction_notes: str
    next_follow_up_date: datetime | None
    updated_by_user_id: str
    created_at: datetime


class ClaimStatusUpdate(BaseModel):
    status: ClaimStatus


class ClaimStatusResponse(BaseModel):
    id: str
    application_id: str
    claim_sequence: int
    status: ClaimStatus
    alert_created: bool = False
