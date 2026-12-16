"""Leave workflow. Entitlement and payroll fields are configuration only."""
from sqlalchemy import Column, String, Integer, Boolean, Date, DateTime, Text, ForeignKey, CheckConstraint, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel


class LeaveType(BaseModel):
    __tablename__ = "leave_types"
    name = Column(String, nullable=False)
    days_allowed = Column(Integer, nullable=True)
    cycle_months = Column(Integer, nullable=True)
    pay_rule = Column(String, nullable=False, default="full", server_default="full")
    full_pay_days = Column(Integer, nullable=True)
    requires_document = Column(Boolean, nullable=False, default=False, server_default="false")
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_leave_types_org_name"),
        CheckConstraint("pay_rule IN ('full','half','unpaid','tiered')", name="ck_leave_types_pay_rule"),
        CheckConstraint("days_allowed IS NULL OR days_allowed >= 0", name="ck_leave_types_days"),
        CheckConstraint("cycle_months IS NULL OR cycle_months > 0", name="ck_leave_types_cycle"),
        CheckConstraint("full_pay_days IS NULL OR full_pay_days >= 0", name="ck_leave_types_full_days"),
    )


class LeaveRequest(BaseModel):
    __tablename__ = "leave_requests"
    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    leave_type_id = Column(UUID(as_uuid=True), ForeignKey("leave_types.id", ondelete="RESTRICT"), nullable=False, index=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    days = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    document_url = Column(String, nullable=True)  # Existing employee-document GCS object path, never a signed URL.
    status = Column(String, nullable=False, default="pending", server_default="pending", index=True)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decision_note = Column(Text, nullable=True)
    actual_return_date = Column(Date, nullable=True)
    __table_args__ = (
        CheckConstraint("end_date >= start_date AND days >= 0", name="ck_leave_requests_dates"),
        Index("ix_leave_requests_employee_dates", "org_id", "employee_id", "start_date", "end_date"),
        CheckConstraint("actual_return_date IS NULL OR actual_return_date >= start_date", name="ck_leave_requests_return"),
        CheckConstraint("status IN ('pending','approved','rejected','cancelled','completed')", name="ck_leave_requests_status"),
    )


class LeaveReliever(BaseModel):
    __tablename__ = "leave_relievers"
    leave_request_id = Column(UUID(as_uuid=True), ForeignKey("leave_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    reliever_employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False, index=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_leave_relievers_dates"),
        Index("ix_leave_relievers_employee_dates", "org_id", "reliever_employee_id", "start_date", "end_date"),
    )
