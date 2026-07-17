import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.core.security import EncryptedString


class Base(DeclarativeBase):
    pass


class LeadStatus(str, enum.Enum):
    NEW = "NEW"
    CALLED = "CALLED"
    CALL_CUT = "CALL_CUT"
    NO_RESPONSE = "NO_RESPONSE"
    LINE_BUSY = "LINE_BUSY"
    INTERESTED = "INTERESTED"
    NOT_INTERESTED = "NOT_INTERESTED"
    LEAD_CLOSED = "LEAD_CLOSED"


class LoanStatus(str, enum.Enum):
    PROFILE_BUILDING = "PROFILE_BUILDING"
    LOGIN_DONE = "LOGIN_DONE"
    SANCTIONED = "SANCTIONED"
    DISBURSED = "DISBURSED"
    CLOSED = "CLOSED"
    REJECTED = "REJECTED"


class PolicyYear(str, enum.Enum):
    Y2015 = "2015"
    Y2020 = "2020"
    Y2022 = "2022"
    Y2026 = "2026"


class PolicyType(str, enum.Enum):
    CAPITAL_SUBSIDY = "CAPITAL_SUBSIDY"
    INTEREST_SUBSIDY = "INTEREST_SUBSIDY"
    ELECTRIC_SUBSIDY = "ELECTRIC_SUBSIDY"


class ApplicationStatus(str, enum.Enum):
    APPLICATION_PREPARATION = "APPLICATION_PREPARATION"
    SUBMITTED_TO_DEPT = "SUBMITTED_TO_DEPT"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CLAIM_PROCESSING = "CLAIM_PROCESSING"
    ARCHIVED = "ARCHIVED"


class FileLocation(str, enum.Enum):
    OFFICE_DESK = "OFFICE_DESK"
    DIAC_DEPARTMENT = "DIAC_DEPARTMENT"
    REJECTION_DESK = "REJECTION_DESK"


class ClaimStatus(str, enum.Enum):
    LOCKED = "LOCKED"
    DUE = "DUE"
    SUBMITTED_TO_GOVT = "SUBMITTED_TO_GOVT"
    APPROVED = "APPROVED"
    PAID_PARTIAL = "PAID_PARTIAL"
    PAID_FULL = "PAID_FULL"
    REJECTED = "REJECTED"


class AlertType(str, enum.Enum):
    CLAIM_UNLOCKED = "CLAIM_UNLOCKED"
    STAGNANT_CASE_ALERT = "STAGNANT_CASE_ALERT"
    DIAC_GOVERNMENT_DELAY_ALERT = "DIAC_GOVERNMENT_DELAY_ALERT"
    FINANCIAL_SHORTFALL_ALERT = "FINANCIAL_SHORTFALL_ALERT"


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    EMPLOYEE = "EMPLOYEE"
    SYSTEM = "SYSTEM"


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Customer(UUIDMixin, Base):
    __tablename__ = "customers"
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(255))
    government_portal_username: Mapped[str | None] = mapped_column(EncryptedString())
    government_portal_password: Mapped[str | None] = mapped_column(EncryptedString())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    lead_history: Mapped[list["CRMLeadHistory"]] = relationship(cascade="all, delete-orphan")
    loans: Mapped[list["LoanConsultation"]] = relationship(cascade="all, delete-orphan")
    subsidy_applications: Mapped[list["SubsidyApplication"]] = relationship(
        cascade="all, delete-orphan"
    )


class User(UUIDMixin, Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CRMLeadHistory(UUIDMixin, Base):
    __tablename__ = "crm_lead_history"
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_status: Mapped[LeadStatus] = mapped_column(Enum(LeadStatus), nullable=False, index=True)
    interaction_notes: Mapped[str] = mapped_column(Text, nullable=False)
    next_follow_up_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    updated_by_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoanConsultation(UUIDMixin, Base):
    __tablename__ = "loan_consultations"
    __table_args__ = (
        CheckConstraint("duration_months BETWEEN 1 AND 3", name="ck_loan_duration_1_3"),
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    requested_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    disbursed_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    status: Mapped[LoanStatus] = mapped_column(Enum(LoanStatus), nullable=False, index=True)
    duration_months: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SubsidyApplication(UUIDMixin, Base):
    __tablename__ = "subsidy_applications"
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    diac_application_number: Mapped[str | None] = mapped_column(String(100), unique=True)
    policy_year: Mapped[PolicyYear] = mapped_column(Enum(PolicyYear), nullable=False)
    policy_type: Mapped[PolicyType] = mapped_column(Enum(PolicyType), nullable=False)
    global_status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus), nullable=False, index=True
    )
    file_location: Mapped[FileLocation] = mapped_column(Enum(FileLocation), nullable=False)
    base_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    expected_subsidy_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    actual_total_received_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00")
    )
    automation_frozen: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), index=True
    )
    claims: Mapped[list["SubsidyClaim"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )


class SubsidyClaim(UUIDMixin, Base):
    __tablename__ = "subsidy_claims"
    __table_args__ = (
        CheckConstraint("claim_sequence BETWEEN 1 AND 10", name="ck_claim_sequence_1_10"),
        UniqueConstraint("application_id", "claim_sequence", name="uq_application_claim_sequence"),
    )
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subsidy_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ClaimStatus] = mapped_column(Enum(ClaimStatus), nullable=False, index=True)
    expected_claim_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    received_claim_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0.00")
    )
    submitted_date: Mapped[date | None] = mapped_column(Date)
    approval_date: Mapped[date | None] = mapped_column(Date)
    payment_received_date: Mapped[date | None] = mapped_column(Date)
    application: Mapped[SubsidyApplication] = relationship(back_populates="claims")


class InternalAlert(UUIDMixin, Base):
    __tablename__ = "internal_alerts"
    __table_args__ = (
        UniqueConstraint("alert_type", "entity_type", "entity_id", name="uq_active_alert_entity"),
    )
    alert_type: Mapped[AlertType] = mapped_column(Enum(AlertType), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
