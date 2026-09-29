"""Daily log models for zone manager shift reporting."""
from sqlalchemy import Column, String, Date, DateTime, ForeignKey, Text, Boolean, UniqueConstraint, Index, func
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel


class DailyLog(BaseModel):
    """Daily shift log submitted by a zone manager for a site."""
    __tablename__ = "daily_logs"

    zone_id = Column(UUID(as_uuid=True), ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    submitted_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    log_date = Column(Date, nullable=False, index=True)
    submission_time = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    morning_submitted = Column(Boolean, nullable=False, default=False, server_default="false")
    morning_submitted_at = Column(DateTime(timezone=True), nullable=True)
    evening_submitted = Column(Boolean, nullable=False, default=False, server_default="false")
    evening_submitted_at = Column(DateTime(timezone=True), nullable=True)
    log_status = Column(String, nullable=False, default="incomplete", server_default="incomplete")
    overall_status = Column(String, nullable=False, default="normal", server_default="normal")  # normal|incident|critical
    notes = Column(Text, nullable=True)

    attendance = relationship("DailyLogAttendance", back_populates="log", cascade="all, delete-orphan")
    incidents = relationship("DailyLogIncident", back_populates="log", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("org_id", "site_id", "log_date", name="uq_daily_logs_org_site_date"),
        Index("ix_daily_logs_org_log_date", "org_id", log_date.desc()),
        Index("ix_daily_logs_org_site_log_date", "org_id", "site_id", log_date.desc()),
        Index("ix_daily_logs_org_zone_log_date", "org_id", "zone_id", log_date.desc()),
        Index("ix_daily_logs_org_log_status", "org_id", "log_status"),
    )


class DailyLogAttendance(BaseModel):
    """Per-guard attendance record within a daily log."""
    __tablename__ = "daily_log_attendance"

    log_id = Column(UUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_name = Column(String, nullable=False)  # snapshot at log submission time
    guard_no = Column(String, nullable=True)         # snapshot
    shift_assignment = Column(String, nullable=False, default="both", server_default="both")
    morning_status = Column(String, nullable=False, default="present", server_default="present")
    evening_status = Column(String, nullable=False, default="present", server_default="present")
    morning_notes = Column(Text, nullable=True)
    evening_notes = Column(Text, nullable=True)

    log = relationship("DailyLog", back_populates="attendance")
    __table_args__ = (UniqueConstraint("log_id", "employee_id", name="uq_daily_log_attendance_employee"),)


class DailyLogIncident(BaseModel):
    """An incident recorded within a daily log."""
    __tablename__ = "daily_log_incidents"

    log_id = Column(UUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_type = Column(String, nullable=False)  # guard_absent|theft|complaint|injury|misconduct|other
    description = Column(Text, nullable=False)
    severity = Column(String, nullable=False, default="low", server_default="low")  # low|medium|high
    reported_by = Column(String, nullable=True)

    log = relationship("DailyLog", back_populates="incidents")
