"""Notification model for in-app alerts and approval workflows."""
from sqlalchemy import Column, String, Text, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel


class Notification(BaseModel):
    """In-app notification for users."""
    __tablename__ = "notifications"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String, nullable=False)                  # site_deactivation_request|site_deactivation_approved|site_deactivation_rejected|...
    title = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    reference_type = Column(String, nullable=True)         # site|employee|...
    reference_id = Column(UUID(as_uuid=True), nullable=True)
    action_url = Column(String, nullable=True)
    is_read = Column(Boolean, default=False, nullable=False, server_default="false")
    requires_action = Column(Boolean, default=False, nullable=False, server_default="false")
