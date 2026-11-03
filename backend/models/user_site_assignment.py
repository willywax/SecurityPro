"""User-to-site access assignments, following user_zone_assignments."""
from sqlalchemy import Column, String, Date, ForeignKey, CheckConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel


class UserSiteAssignment(BaseModel):
    __tablename__ = "user_site_assignments"
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_date = Column(Date, nullable=False)
    status = Column(String, nullable=False, default="active", server_default="active")
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="ck_user_site_assignment_status"),
        Index("ix_user_site_assignments_scope", "org_id", "user_id", "status"),
    )
