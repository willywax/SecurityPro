"""DB-backed SMS queue processing.

Cloud Run allocates CPU only while a request is in flight (presumed; see docs/DEPLOYMENT.md), so nothing runs
after a response. Work is done inside a request with a time budget:
- POST /sms/campaigns (send now) processes immediately;
- POST /sms/campaigns/{id}/process continues a campaign;
- POST /sms/dispatch (Cloud Scheduler, shared token) processes due scheduled and unfinished campaigns.

Safety: messages are claimed by committing `attempted_at` BEFORE the provider call (row lock with SKIP LOCKED,
so two instances never claim the same row). A claimed row is never sent again: if the process dies after
claiming, the row is marked failed ("outcome unknown") once it is older than STALE_AFTER. Missing an SMS is
preferred to sending it twice.
"""
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select, update, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from models.sms import SmsCampaign, SmsMessage
from services.beem import BeemClient
from services.sms_settings import org_client
from utils.sms import group_by_text, chunked

logger = logging.getLogger(__name__)

CLAIM_SIZE = 1000
STALE_AFTER = timedelta(minutes=10)
DEFAULT_BUDGET_SECONDS = 20.0
FINAL_STATUSES = {"sent", "partial", "failed", "cancelled"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _claim(db: AsyncSession, campaign_id: UUID, org_id: UUID, limit: int) -> list:
    """Lock the campaign, re-check it may send, claim up to `limit` messages and commit the claim."""
    campaign = (await db.execute(
        select(SmsCampaign).where(SmsCampaign.id == campaign_id, SmsCampaign.org_id == org_id).with_for_update()
    )).scalar_one_or_none()
    if campaign is None or campaign.status in FINAL_STATUSES or campaign.status == "draft":
        await db.commit()
        return []
    if campaign.scheduled_at is not None and campaign.scheduled_at > _now():
        await db.commit()
        return []
    rows = (await db.execute(
        select(SmsMessage)
        .where(SmsMessage.campaign_id == campaign_id, SmsMessage.org_id == org_id,
               SmsMessage.status == "pending", SmsMessage.attempted_at.is_(None))
        .order_by(SmsMessage.created_at, SmsMessage.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )).scalars().all()
    stamp = _now()
    for row in rows:
        row.attempted_at = stamp
    if rows and campaign.status == "queued":
        campaign.status = "sending"
    await db.commit()
    return list(rows)


async def _send_claimed(db: AsyncSession, campaign_id: UUID, org_id: UUID, rows: list, client: BeemClient) -> int:
    """Send claimed rows grouped by identical text; mark each row from its batch outcome. Returns provider invalid count."""
    invalid_total = 0
    groups = group_by_text([(row.rendered_text, row) for row in rows])
    for text, members in groups.items():
        for batch in chunked(members, client.max_batch):
            result = await client.send_batch(text, [m.phone for m in batch])
            stamp = _now()
            for m in batch:
                if result.ok:
                    m.status, m.provider_message_id, m.sent_at, m.error = "sent", result.request_id, stamp, None
                else:
                    m.status, m.error = "failed", result.error
            invalid_total += result.invalid if result.ok else 0
            if not result.ok:
                logger.warning("SMS batch failed for campaign %s (%d recipients): %s", campaign_id, len(batch), result.error)
            await db.commit()
    if invalid_total:
        await db.execute(update(SmsCampaign).where(SmsCampaign.id == campaign_id, SmsCampaign.org_id == org_id)
                         .values(provider_invalid_count=SmsCampaign.provider_invalid_count + invalid_total))
        await db.commit()
    return invalid_total


async def _expire_stale(db: AsyncSession, campaign_id: UUID, org_id: UUID) -> None:
    await db.execute(
        update(SmsMessage)
        .where(SmsMessage.campaign_id == campaign_id, SmsMessage.org_id == org_id,
               SmsMessage.status == "pending", SmsMessage.attempted_at.is_not(None),
               SmsMessage.attempted_at < _now() - STALE_AFTER)
        .values(status="failed", error="Send outcome unknown (interrupted); not retried to avoid a duplicate SMS")
    )
    await db.commit()


async def _finalise(db: AsyncSession, campaign_id: UUID, org_id: UUID) -> Optional[SmsCampaign]:
    campaign = (await db.execute(
        select(SmsCampaign).where(SmsCampaign.id == campaign_id, SmsCampaign.org_id == org_id).with_for_update()
    )).scalar_one_or_none()
    if campaign is None or campaign.status in FINAL_STATUSES:
        await db.commit()
        return campaign
    counts = dict((await db.execute(
        select(SmsMessage.status, func.count())
        .where(SmsMessage.campaign_id == campaign_id, SmsMessage.org_id == org_id)
        .group_by(SmsMessage.status)
    )).all())
    if counts.get("pending", 0) == 0 and campaign.status in ("queued", "sending"):
        sent = counts.get("sent", 0) + counts.get("delivered", 0)
        failed = counts.get("failed", 0)
        campaign.status = "sent" if failed == 0 else ("failed" if sent == 0 else "partial")
        campaign.sent_at = _now()
    await db.commit()
    return campaign


async def process_campaign(db: AsyncSession, campaign_id: UUID, org_id: UUID, client: BeemClient,
                           budget_seconds: float = DEFAULT_BUDGET_SECONDS) -> Optional[SmsCampaign]:
    """Send as much of one campaign as the budget allows, then update its status."""
    deadline = time.monotonic() + budget_seconds
    while time.monotonic() < deadline:
        current_client = await org_client(db, org_id, client)
        if not current_client.enabled or not current_client.configured:
            await db.commit()
            break
        rows = await _claim(db, campaign_id, org_id, CLAIM_SIZE)
        if not rows:
            break
        await _send_claimed(db, campaign_id, org_id, rows, current_client)
    await _expire_stale(db, campaign_id, org_id)
    return await _finalise(db, campaign_id, org_id)


async def dispatch_due(db: AsyncSession, client: BeemClient,
                       budget_seconds: float = DEFAULT_BUDGET_SECONDS) -> dict:
    """System-level: process due campaigns of every org, oldest first, within the budget."""
    deadline = time.monotonic() + budget_seconds
    due = (await db.execute(
        select(SmsCampaign.id, SmsCampaign.org_id)
        .where(SmsCampaign.status.in_(("queued", "sending")),
               or_(SmsCampaign.scheduled_at.is_(None), SmsCampaign.scheduled_at <= _now()))
        .order_by(func.coalesce(SmsCampaign.scheduled_at, SmsCampaign.created_at))
        .limit(50)
    )).all()
    await db.commit()
    processed = []
    for campaign_id, org_id in due:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        campaign = await process_campaign(db, campaign_id, org_id, client, remaining)
        processed.append({"id": str(campaign_id), "status": campaign.status if campaign else None})
    return {"due": len(due), "processed": processed}
