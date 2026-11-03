"""Employee status history: every status change is logged (create, offboard, rehire, PUT, contract expiry).

Runs router functions directly against the disposable Docker Postgres (DATABASE_URL must be localhost).
Single test method on purpose: db.session owns a module-level engine bound to one event loop.
"""
import asyncio
import os
import unittest
from datetime import date, timedelta
from uuid import UUID

DB_URL = os.environ.get("DATABASE_URL", "")


@unittest.skipUnless("localhost" in DB_URL or "127.0.0.1" in DB_URL, "needs the Docker test DB")
class EmployeeStatusHistoryTest(unittest.TestCase):
    def test_full_flow(self):
        asyncio.run(self._flow())

    async def _flow(self):
        from sqlalchemy import select
        from db.session import AsyncSessionLocal, engine
        from seed import seed_database
        from models.auth import User
        from models.employee import EmployeeContract
        from models.enums import ContractStatus
        from routers import employees as r
        from server import run_contract_expiry_check

        try:
            await seed_database()
            async with AsyncSessionLocal() as db:
                admin = (await db.execute(select(User).where(User.email == "admin@securityops.com"))).scalar_one()
                tok = {"org_id": str(admin.org_id), "sub": str(admin.id), "role": "admin"}
                org_id = admin.org_id

                emp = await r.create_employee(r.EmployeeCreate(
                    first_name="Hist", last_name="Test", physical_address="Dar es Salaam", nationality="Tanzanian", phone_1="0712345678",
                    job_title="Guard"), db, tok)
                eid = emp["id"] if isinstance(emp, dict) else emp.id
                eid = UUID(str(eid))

                async def hist():
                    return await r.get_status_history(eid, db, tok)

                h = await hist()
                self.assertEqual([(x.previous_status, x.new_status) for x in h], [(None, "active")])
                self.assertEqual(h[0].changed_by_name, f"{admin.first_name} {admin.last_name}".strip())

                await r.offboard_employee(eid, r.OffboardRequest(
                    departure_reason=r.DepartureReason.RESIGNED, last_working_date=date.today(),
                    departure_notes="Personal reasons"), db, tok)
                h = await hist()
                self.assertEqual((h[0].previous_status, h[0].new_status), ("active", "resigned"))
                self.assertEqual((h[0].reason, h[0].notes), ("resigned", "Personal reasons"))

                await r.rehire_employee(eid, r.RehireRequest(rehire_date=date.today(), notes="Back"), db, tok)
                h = await hist()
                self.assertEqual((h[0].previous_status, h[0].new_status), ("resigned", "rehired"))
                self.assertEqual((h[0].notes, h[0].employment_period_number), ("Back", 2))

                # PUT with a changed status is logged; same status or no status is not
                n = len(await hist())
                await r.update_employee(eid, r.EmployeeUpdate(notes="x"), db, tok)
                await r.update_employee(eid, r.EmployeeUpdate(employment_status=r.EmploymentStatus.REHIRED), db, tok)
                self.assertEqual(len(await hist()), n)
                await r.update_employee(eid, r.EmployeeUpdate(employment_status=r.EmploymentStatus.ACTIVE), db, tok)
                h = await hist()
                self.assertEqual((h[0].previous_status, h[0].new_status), ("rehired", "active"))

                # Contract auto-expiry (endpoint and startup job) logs a system change
                db.add(EmployeeContract(
                    org_id=org_id, employee_id=eid, contract_number="CONHIST1",
                    start_date=date.today() - timedelta(days=60), end_date=date.today() - timedelta(days=1),
                    status=ContractStatus.ACTIVE))
                await db.commit()
                await run_contract_expiry_check()
                db.expire_all()
                h = await hist()
                self.assertEqual((h[0].previous_status, h[0].new_status), ("active", "inactive"))
                self.assertEqual(h[0].reason, "Contract expired automatically")
                self.assertIsNone(h[0].changed_by)
                self.assertIsNone(h[0].changed_by_name)
        finally:
            await engine.dispose()


if __name__ == "__main__":
    unittest.main()
