"""One small PostgreSQL-only check for seeding and concurrent schedule writes."""
import asyncio
import os
from datetime import date
from urllib.parse import urlparse
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from db.base import Base  # Register relationship targets.
from models.organization import Organization
from models.employee import Employee
from models.leave import LeaveType, LeaveRequest
from services.leave_service import seed_leave_types, lock_schedule, ensure_free


@pytest.mark.skipif(urlparse(os.getenv("DATABASE_URL", "")).hostname not in {"localhost", "127.0.0.1"}, reason="requires disposable local PostgreSQL")
def test_seed_idempotence_and_concurrent_requests():
    asyncio.run(run_check())


async def run_check():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    org, guard = uuid4(), uuid4()
    try:
        async with sessions() as db:
            db.add(Organization(id=org, org_id=org, name="Leave concurrency test", slug=f"leave-{org}"))
            db.add(Employee(id=guard, org_id=org, employee_id="LEAVE-TEST", first_name="Test", last_name="Guard", physical_address="Test only"))
            await db.flush()
            await seed_leave_types(db, org)
            types = (await db.execute(select(LeaveType).where(LeaveType.org_id == org))).scalars().all()
            assert len(types) == 6
            annual = next(row for row in types if row.name == "Annual")
            annual.days_allowed = 45
            await db.flush()
            await seed_leave_types(db, org)
            await db.refresh(annual)
            assert annual.days_allowed == 45
            assert {row.name for row in types if not row.active} == {"Maternity", "Compassionate"}
            kind = annual.id
            await db.commit()

        async def submit():
            async with sessions() as db:
                await lock_schedule(db, org)
                try:
                    await ensure_free(db, org, guard, date(2026, 1, 1), date(2026, 1, 3))
                except HTTPException as exc:
                    assert exc.status_code == 400
                    await db.rollback()
                    return "blocked"
                db.add(LeaveRequest(org_id=org, employee_id=guard, leave_type_id=kind,
                    start_date=date(2026, 1, 1), end_date=date(2026, 1, 3), days=3, reason="Test"))
                await db.commit()
                return "created"

        assert sorted(await asyncio.gather(submit(), submit())) == ["blocked", "created"]
    finally:
        async with sessions() as db:
            for model in (LeaveRequest, LeaveType, Employee, Organization):
                await db.execute(delete(model).where(model.org_id == org))
            await db.commit()
        await engine.dispose()
