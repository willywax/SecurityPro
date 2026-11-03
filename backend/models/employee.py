"""Employee and related models."""
from sqlalchemy import Column, String, Text, Date, DateTime, ForeignKey, Enum as SQLEnum, Boolean, Integer, Float, func
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel
from models.enums import (
    Gender,
    MaritalStatus,
    EmploymentStatus,
    IDType,
    ContractType,
    ContractStatus,
    Relationship,
    DepartureReason,
    AvailabilityStatus,
    EmployeeType,
)
import uuid


class Employee(BaseModel):
    """Employee model for HR management."""
    __tablename__ = "employees"

    # Auto-generated IDs
    employee_id = Column(String, nullable=False, index=True)  # EMP0001, EMP0002, etc.
    guard_no = Column(String, nullable=True, index=True)  # G0001, G0002, etc.

    # Personal Information
    profile_photo = Column(String, nullable=True)   # legacy local path
    photo_path = Column(String, nullable=True)       # GCS object path
    first_name = Column(String, nullable=False)
    middle_name = Column(String, nullable=True)
    last_name = Column(String, nullable=False)
    gender = Column(SQLEnum(Gender, name="gender", create_type=True), nullable=True)
    date_of_birth = Column(Date, nullable=True)
    marital_status = Column(SQLEnum(MaritalStatus, name="marital_status", create_type=True), nullable=True)
    nationality = Column(String, nullable=True)
    nin = Column(String, nullable=True)  # National Identification Number

    # Contact Information
    phone_1 = Column(String, nullable=True)
    phone_2 = Column(String, nullable=True)
    email = Column(String, nullable=True)
    physical_address = Column(String, nullable=False)
    region = Column(String, nullable=True)
    region_id = Column(UUID(as_uuid=True), ForeignKey("regions.id", ondelete="SET NULL"), nullable=True, index=True)
    # postal_address is retired in favor of region
    postal_address = Column(String, nullable=True)

    # Employment Information
    education_background = Column(String, nullable=True)
    job_title = Column(String, nullable=True)
    employee_type = Column(
        SQLEnum(
            EmployeeType,
            name="employee_type",
            create_type=True,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        default=EmployeeType.GUARD,
        server_default="guard",
        index=True,
    )
    employment_status = Column(
        SQLEnum(EmploymentStatus, name="employment_status", create_type=True),
        default=EmploymentStatus.ACTIVE,
        nullable=False
    )
    hire_date = Column(Date, nullable=True)
    termination_date = Column(Date, nullable=True)
    notes = Column(String, nullable=True)

    # Turnover tracking (added for high staff turnover)
    total_employment_periods = Column(Integer, nullable=False, default=1, server_default='1')
    original_hire_date = Column(Date, nullable=True)
    current_period_id = Column(
        UUID(as_uuid=True),
        ForeignKey("employment_periods.id", ondelete="SET NULL", use_alter=True, name="fk_employee_current_period"),
        nullable=True,
    )

    # Site allocation tracking
    current_site_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sites.id", ondelete="SET NULL"),
        nullable=True,
    )
    availability_status = Column(
        SQLEnum(
            AvailabilityStatus,
            name="availability_status",
            create_type=True,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        default=AvailabilityStatus.AVAILABLE,
        server_default="available",
    )

    # Relationships
    user = relationship("User", back_populates="employee", foreign_keys="User.employee_id")
    bank_accounts = relationship("EmployeeBankAccount", back_populates="employee", cascade="all, delete-orphan")
    referees = relationship("EmployeeReferee", back_populates="employee", cascade="all, delete-orphan")
    next_of_kin = relationship("EmployeeNextOfKin", back_populates="employee", cascade="all, delete-orphan")
    contracts = relationship("EmployeeContract", back_populates="employee", cascade="all, delete-orphan")
    documents = relationship("EmployeeDocument", back_populates="employee", cascade="all, delete-orphan")
    employment_history = relationship("EmploymentHistory", back_populates="employee", cascade="all, delete-orphan")
    payrolls = relationship("Payroll", back_populates="employee", cascade="all, delete-orphan")
    region_obj = relationship("Region", back_populates="employees", foreign_keys=[region_id])
    zone_manager_assignments = relationship("ZoneManager", back_populates="employee", cascade="all, delete-orphan")
    employment_periods_list = relationship(
        "EmploymentPeriod",
        back_populates="employee",
        foreign_keys="EmploymentPeriod.employee_id",
        cascade="all, delete-orphan",
        order_by="EmploymentPeriod.period_number",
    )
    current_period = relationship(
        "EmploymentPeriod",
        foreign_keys=[current_period_id],
        post_update=True,
    )
    current_site = relationship("Site", foreign_keys=[current_site_id])
    site_allocations = relationship(
        "EmployeeSiteAllocation",
        back_populates="employee",
        foreign_keys="EmployeeSiteAllocation.employee_id",
        order_by="EmployeeSiteAllocation.start_date.desc()",
    )
    transfers = relationship(
        "GuardTransfer",
        back_populates="employee",
        foreign_keys="GuardTransfer.employee_id",
        order_by="GuardTransfer.transfer_date.desc()",
    )


class EmployeeBankAccount(BaseModel):
    """Employee banking information."""
    __tablename__ = "employee_bank_accounts"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    bank_name = Column(String, nullable=False)
    bank_branch = Column(String, nullable=True)
    account_name = Column(String, nullable=False)
    account_number = Column(String, nullable=False)

    # Relationships
    employee = relationship("Employee", back_populates="bank_accounts")


class EmployeeReferee(BaseModel):
    """Employee reference contacts."""
    __tablename__ = "employee_referees"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name = Column(String, nullable=False)
    referee_relationship = Column(
        SQLEnum(
            Relationship,
            name="relationship",
            native_enum=False,
            create_constraint=False,
            validate_strings=True,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
    )
    phone_number = Column(String, nullable=False)
    alternate_phone = Column(String, nullable=True)
    id_type = Column(SQLEnum(IDType, name="id_type", create_type=True), nullable=False)
    id_number = Column(String, nullable=False)
    id_softcopy_file = Column(String, nullable=True)
    address = Column(String, nullable=False)
    occupation = Column(String, nullable=False)
    notes = Column(String, nullable=True)

    # Relationships
    employee = relationship("Employee", back_populates="referees")


class EmployeeNextOfKin(BaseModel):
    """Employee emergency contacts."""
    __tablename__ = "employee_next_of_kin"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name = Column(String, nullable=False)
    kin_relationship = Column(
        SQLEnum(
            Relationship,
            name="relationship",
            native_enum=False,
            create_constraint=False,
            validate_strings=True,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
    )
    phone_1 = Column(String, nullable=False)
    phone_2 = Column(String, nullable=True)
    address = Column(String, nullable=False)
    occupation = Column(String, nullable=True)
    id_type = Column(SQLEnum(IDType, name="id_type_nok", create_type=True), nullable=False)
    id_number = Column(String, nullable=False)
    id_softcopy_file = Column(String, nullable=True)
    notes = Column(String, nullable=True)

    # Relationships
    employee = relationship("Employee", back_populates="next_of_kin")


class EmployeeContract(BaseModel):
    """Employee employment contracts."""
    __tablename__ = "employee_contracts"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    contract_number = Column(String, nullable=False, index=True)  # CON0001, CON0002, etc.
    contract_type = Column(SQLEnum(ContractType, name="contract_type", create_type=True), nullable=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)
    duration_months = Column(Integer, nullable=True)
    probation_months = Column(Integer, nullable=True)
    salary_amount = Column(Float, nullable=True)
    job_title_on_contract = Column(String, nullable=True)
    workstation_site = Column(String, nullable=True)
    signed_date = Column(Date, nullable=True)
    employee_signed = Column(Boolean, default=False, nullable=False)
    employer_signed = Column(Boolean, default=False, nullable=False)
    contract_document_file = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    status = Column(
        SQLEnum(ContractStatus, name="contract_status", create_type=True),
        default=ContractStatus.ACTIVE,
        nullable=False
    )
    # Termination fields
    termination_reason = Column(Text, nullable=True)
    termination_date = Column(Date, nullable=True)
    terminated_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    auto_expired = Column(Boolean, default=False, nullable=False)
    superseded_by = Column(UUID(as_uuid=True), ForeignKey("employee_contracts.id", ondelete="SET NULL"), nullable=True)
    # Extension fields
    extended_from_id = Column(UUID(as_uuid=True), ForeignKey("employee_contracts.id", ondelete="SET NULL"), nullable=True, index=True)
    is_extension = Column(Boolean, default=False, nullable=False)

    # Relationships
    employee = relationship("Employee", back_populates="contracts")


class EmployeeDocument(BaseModel):
    """Employee document attachments (GCS-backed)."""
    __tablename__ = "employee_documents"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    document_type = Column(String, nullable=False)  # national_id|referee_id|next_of_kin_id|contract|certificate|disciplinary_letter|other
    # Legacy columns (kept for backward compat)
    name = Column(String, nullable=True)
    file_url = Column(String, nullable=True)
    expiry_date = Column(Date, nullable=True)
    # New GCS-backed columns
    title = Column(String, nullable=True)             # user-provided label, e.g. "NIDA Card"
    original_filename = Column(String, nullable=True)
    gcs_path = Column(String, nullable=True)          # GCS object path (never a URL)
    file_size_bytes = Column(Integer, nullable=True)
    mime_type = Column(String, nullable=True)
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(String, nullable=True)

    # Relationships
    employee = relationship("Employee", back_populates="documents")


class EmploymentHistory(BaseModel):
    """Employee previous employment history."""
    __tablename__ = "employment_history"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    employer_name = Column(String, nullable=False)
    job_title = Column(String, nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)
    reason_for_leaving = Column(String, nullable=True)
    reference_contact = Column(String, nullable=True)
    notes = Column(String, nullable=True)

    # Relationships
    employee = relationship("Employee", back_populates="employment_history")


class EmploymentPeriod(BaseModel):
    """Tracks each distinct employment period for guards who leave and rejoin."""
    __tablename__ = "employment_periods"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_number = Column(Integer, nullable=False)  # 1, 2, 3 ... per employee
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)  # null while still active
    departure_reason = Column(
        SQLEnum(DepartureReason, name="departure_reason", create_type=True),
        nullable=True,
    )
    departure_notes = Column(Text, nullable=True)
    rehire_date = Column(Date, nullable=True)
    rehired_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String, nullable=False, default="active", server_default="active")  # active | ended

    # Relationships
    employee = relationship("Employee", back_populates="employment_periods_list", foreign_keys=[employee_id])


class EmployeeStatusHistory(BaseModel):
    """Append-only audit log of every employment_status transition."""
    __tablename__ = "employee_status_history"

    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_status = Column(String, nullable=True)  # lowercase status value; null for the first record
    new_status = Column(String, nullable=False)      # lowercase status value
    changed_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # null = system
    changed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    employment_period_number = Column(Integer, nullable=True)
