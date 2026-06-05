"""Notifications router — in-app alerts and approval workflow notifications."""
from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from uuid import UUID

from db.dependencies import get_db
from models.notification import Notification
from utils.auth import get_token_data

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationResponse(BaseModel):
    id: UUID
    org_id: UUID
    user_id: UUID
    type: str
    title: str
    message: str
    reference_type: Optional[str] = None
    reference_id: Optional[UUID] = None
    action_url: Optional[str] = None
    is_read: bool
    requires_action: bool
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


@router.get("", response_model=List[NotificationResponse])
async def get_notifications(
    unread: Optional[bool] = Query(None),
    requires_action: Optional[bool] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    user_id = UUID(token_data.get("sub"))
    query = select(Notification).where(Notification.user_id == user_id)

    if unread is True:
        query = query.where(Notification.is_read == False)
    elif unread is False:
        query = query.where(Notification.is_read == True)

    if requires_action is not None:
        query = query.where(Notification.requires_action == requires_action)

    query = query.order_by(Notification.created_at.desc()).limit(20)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/unread-count")
async def get_unread_count(
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    user_id = UUID(token_data.get("sub"))
    result = await db.execute(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read == False,
        )
    )
    count = len(result.scalars().all())
    return {"count": count}


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_read(
    notification_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    user_id = UUID(token_data.get("sub"))
    notif = (await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )).scalar_one_or_none()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")
    notif.is_read = True
    await db.commit()
    await db.refresh(notif)
    return notif


@router.patch("/read-all")
async def mark_all_read(
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    user_id = UUID(token_data.get("sub"))
    result = await db.execute(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read == False,
        )
    )
    notifs = result.scalars().all()
    for n in notifs:
        n.is_read = True
    await db.commit()
    return {"message": f"Marked {len(notifs)} notifications as read", "count": len(notifs)}
