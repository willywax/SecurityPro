"""Exercise the router query code without importing application configuration.

Only the authorized router source is loaded; fixture mappings use the documented schema.
Run: python -m unittest discover -s backend/tests -p test_issuance_filters.py
"""
import ast
import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional
from uuid import UUID
import unittest

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import (Boolean, Column, Date, Float, Integer, String, Uuid,
                        Numeric, and_, or_, cast, create_engine, func, select)
from sqlalchemy.orm import Session, declarative_base

Base = declarative_base()


def model(name, columns):
    return type(name, (Base,), {"__tablename__": name,
        "id": Column(Uuid, primary_key=True), "org_id": Column(Uuid), **columns})


Employee = model("employees", {"region_id": Column(Uuid)})
Site = model("sites", {"region_id": Column(Uuid)})
Region = model("regions", {"zone_id": Column(Uuid), "region_name": Column(String)})
Zone = model("zones", {"zone_name": Column(String)})
AssetType = model("asset_types", {"type_name": Column(String)})
InventoryItem = model("inventory_items", {"asset_type_id": Column(Uuid),
    "item_name": Column(String), "unit_cost": Column(Float)})
InventoryIssuance = model("inventory_issuances", {
    "item_id": Column(Uuid), "issued_to_type": Column(String), "issued_to_id": Column(Uuid),
    "quantity_issued": Column(Integer), "quantity_returned": Column(Integer),
    "status": Column(String), "return_status": Column(String),
    "absconded": Column(Boolean), "issue_date": Column(Date)})


class AsyncDB:
    def __init__(self, session):
        self.session = session

    async def execute(self, query):
        return self.session.execute(query)


def uid(n):
    return UUID(int=n)


class IssuanceFiltersTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        with self.engine.connect() as connection:
            connection.connection.create_function("greatest", 2, max)
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.db = AsyncDB(self.session)
        self.allowed = None

        async def scope(user_id, role, org_id, db):
            return None if role in {"admin", "director", "hr"} else self.allowed

        namespace = dict(globals(), get_zone_ids_for_user=scope)
        source = Path(__file__).resolve().parents[1] / "routers" / "issuances.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        names = {"IssuanceSummary", "issuance_query", "apply_issuance_filters",
                 "filtered_issuance_query", "summarize_issuances"}
        tree.body = [node for node in tree.body if getattr(node, "name", "") in names]
        exec(compile(tree, str(source), "exec"), namespace)
        self.code = namespace
        for cls, rows in [
            (Zone, [(10, dict(zone_name="A")), (11, dict(zone_name="B"))]),
            (Region, [(20, dict(zone_id=uid(10), region_name="A1")),
                      (21, dict(zone_id=uid(10), region_name="A2")),
                      (22, dict(zone_id=uid(11), region_name="B1"))]),
            (Employee, [(30, dict(region_id=uid(20))), (31, dict(region_id=uid(22))),
                        (32, dict(region_id=None))]),
            (Site, [(30, dict(region_id=uid(21)))]),
            (AssetType, [(40, dict(type_name="Uniform"))]),
            (InventoryItem, [(50, dict(asset_type_id=uid(40), item_name="Shirt", unit_cost=12.50))]),
        ]:
            self.session.add_all(cls(id=uid(i), org_id=uid(1), **values) for i, values in rows)
        fixtures = [
            (60, "employee", 30, 10, 2, "partially_returned", "pending", False),
            (61, "site", 30, 3, 3, "fully_returned", "pending", False),
            (62, "employee", 31, 4, 0, "active", "pending", False),
            (63, "employee", 32, 2, 0, "active", "pending", False),
            (64, "employee", 30, 1, 0, "lost", "absconded", True),
            (65, "employee", 30, 2, 0, "lost", "lost", False),
        ]
        for i, recipient_type, recipient, issued, returned, status, return_status, absconded in fixtures:
            self.session.add(InventoryIssuance(id=uid(i), org_id=uid(1), item_id=uid(50),
                issued_to_type=recipient_type, issued_to_id=uid(recipient), quantity_issued=issued,
                quantity_returned=returned, status=status, return_status=return_status,
                absconded=absconded, issue_date=date(2026, 9, 29)))
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def query(self, role="admin", **filters):
        return asyncio.run(self.code["filtered_issuance_query"](self.db,
            {"org_id": str(uid(1)), "sub": str(uid(2)), "role": role},
            **dict(status_filter=None, issued_to_type="all", item_id=None, **filters)))

    def ids(self, query):
        return {row[0].id.int for row in self.session.execute(query)}

    def test_zone_and_region_narrow_employee_and_site(self):
        self.assertEqual(self.ids(self.query(zone_id=uid(10))), {60, 61, 64, 65})
        self.assertEqual(self.ids(self.query(zone_id=uid(10), region_id=uid(21))), {61})
        self.assertEqual(self.ids(self.query(zone_id=uid(11), region_id=uid(21))), set())
        row = self.session.execute(self.query(region_id=uid(21))).one()
        self.assertEqual(tuple(row)[3:], ("A", "A2"))

    def test_zone_manager_scope_and_empty_assignments(self):
        self.allowed = [uid(10)]
        self.assertEqual(self.ids(self.query(role="zone_manager")), {60, 61, 64, 65})
        self.assertEqual(self.ids(self.query(role="zone_manager", zone_id=uid(11))), set())
        self.allowed = []
        self.assertEqual(self.ids(self.query(role="zone_manager")), set())
        for role in ["hr", "admin", "director"]:
            self.assertEqual(len(self.ids(self.query(role=role))), 6)

    def test_summary_matches_all_filtered_units(self):
        total, summary = asyncio.run(self.code["summarize_issuances"](self.db, self.query(zone_id=uid(10))))
        self.assertEqual(total, 4)
        self.assertEqual((summary.total_issued, summary.total_returned, summary.total_outstanding), (16, 5, 11))
        self.assertEqual(summary.total_value_outstanding, Decimal("137.50"))
        total, summary = asyncio.run(self.code["summarize_issuances"](self.db, self.query(zone_id=uid(99))))
        self.assertEqual((total, summary.total_issued, summary.total_value_outstanding), (0, 0, 0))

    def test_statuses_use_quantities_despite_stale_return_status(self):
        for status, ids in [("active", {60, 62, 63}), ("returned", {61}),
                            ("lost", {65}), ("absconded", {64})]:
            self.assertEqual(self.ids(self.query(return_status=status)), ids)

    def test_date_and_asset_filters(self):
        self.assertEqual(len(self.ids(self.query(date_from=date(2026, 9, 29), date_to=date(2026, 9, 29), asset_type_id=uid(40)))), 6)
        self.assertEqual(self.ids(self.query(asset_type_id=uid(99))), set())
        self.assertEqual(self.ids(self.query(date_from=date(2026, 9, 30))), set())
        with self.assertRaises(HTTPException):
            self.query(date_from=date(2026, 9, 30), date_to=date(2026, 9, 29))

    def test_tenant_isolation_on_recipient_join(self):
        self.session.get(Employee, uid(30)).org_id = uid(999)
        self.session.commit()
        self.assertEqual(self.ids(self.query(zone_id=uid(10))), {61})


if __name__ == "__main__":
    unittest.main()
