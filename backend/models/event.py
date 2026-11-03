"""Site events reported by operations staff."""
from sqlalchemy import Column, String, Text, Date, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel


class Event(BaseModel):
    __tablename__ = "events"
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    event_date = Column(Date, nullable=False)
    status = Column(String, nullable=False, default="open", server_default="open")
