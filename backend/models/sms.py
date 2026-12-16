"""Bulk SMS campaigns and their per-recipient messages (Beem provider)."""
from sqlalchemy import Column, String, Text, Integer, DateTime, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel

CAMPAIGN_STATUSES = ("draft", "queued", "sending", "sent", "partial", "failed", "cancelled")
MESSAGE_STATUSES = ("pending", "sent", "failed", "delivered")
RECIPIENT_TYPES = ("employee", "client", "manual")


class SmsCampaign(BaseModel):
    """One bulk send: the template message plus its counts and lifecycle status."""
    __tablename__ = "sms_campaigns"
    __table_args__ = (
        Index("ix_sms_campaigns_org_created", "org_id", text("created_at DESC")),
    )

    name = Column(String, nullable=False)
    message = Column(Text, nullable=False)  # template, placeholders unrendered
    status = Column(String, nullable=False, default="queued", server_default="queued")  # CAMPAIGN_STATUSES
    recipient_count = Column(Integer, nullable=False, default=0, server_default="0")
    segments = Column(Integer, nullable=False, default=0, server_default="0")  # total across all messages
    scheduled_at = Column(DateTime(timezone=True), nullable=True)  # NULL = send now
    sent_at = Column(DateTime(timezone=True), nullable=True)  # when processing finished
    provider_invalid_count = Column(Integer, nullable=False, default=0, server_default="0")  # Beem "invalid" totals
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class SmsMessage(BaseModel):
    """One recipient of a campaign, with the exact text sent to them."""
    __tablename__ = "sms_messages"
    __table_args__ = (
        Index("ix_sms_messages_campaign_status", "campaign_id", "status"),
    )

    campaign_id = Column(UUID(as_uuid=True), ForeignKey("sms_campaigns.id", ondelete="CASCADE"), nullable=False)
    recipient_type = Column(String, nullable=False)  # RECIPIENT_TYPES
    recipient_id = Column(UUID(as_uuid=True), nullable=True)  # employees.id / clients.id; NULL for manual
    name = Column(String, nullable=True)  # snapshot
    phone = Column(String, nullable=False)  # normalised 255XXXXXXXXX
    rendered_text = Column(Text, nullable=False)
    segments = Column(Integer, nullable=False, default=1, server_default="1")
    status = Column(String, nullable=False, default="pending", server_default="pending")  # MESSAGE_STATUSES
    provider_message_id = Column(String, nullable=True)  # Beem request_id (shared by one batch)
    error = Column(Text, nullable=True)
    attempted_at = Column(DateTime(timezone=True), nullable=True)  # claimed for sending; never re-sent after
    sent_at = Column(DateTime(timezone=True), nullable=True)
