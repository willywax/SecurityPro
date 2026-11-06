"""Isolated HTTP tests using the report implementation and documented schema."""
import ast
import asyncio
import csv
import io
import re
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Optional, List, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel as PydanticModel, Field, model_validator
from sqlalchemy import Boolean, Column, Date, Integer, String, Uuid, and_, or_, create_engine, func, select
from sqlalchemy.orm import Session, declarative_base

from utils.asset_unit_reports import format_unit_cell, unit_csv_sections  # pure helpers, used as-is by the endpoint

Base = declarative_base()

def model(name, **columns):
    return type(name, (Base,), {"__tablename__": name, "id": Column(Uuid, primary_key=True),
        "org_id": Column(Uuid), **columns})

Zone = model("zones", zone_name=Column(String))
Region = model("regions", zone_id=Column(Uuid), region_name=Column(String))
Site = model("sites", site_name=Column(String))
Employee = model("employees", employee_id=Column(String), guard_no=Column(String),
    first_name=Column(String), last_name=Column(String), phone_1=Column(String),
    region_id=Column(Uuid), current_site_id=Column(Uuid), employment_status=Column(String))
InventoryItem = model("inventory_items", item_name=Column(String))
InventoryIssuance = model("inventory_issuances", issued_to_id=Column(Uuid),
    issued_to_type=Column(String), item_id=Column(Uuid), quantity_issued=Column(Integer),
    quantity_returned=Column(Integer), status=Column(String), return_status=Column(String),
    absconded=Column(Boolean), issue_date=Column(Date))
EmploymentStatus = SimpleNamespace(ACTIVE="active", REHIRED="rehired")

def uid(n):
    return UUID(int=n)


class AssetReportTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.token = {"org_id": str(uid(1)), "sub": str(uid(2)), "role": "admin"}
        self.allowed = None

        async def execute(query):
            return self.session.execute(query)
        async def get_db():
            yield SimpleNamespace(execute=execute)
        async def get_token_data():
            return self.token
        async def get_zone_ids_for_user(*args):
            return self.allowed
        self.unit_payload = {"individual_item_ids": [], "held": {}, "former_employees": [], "lost_absconded": []}
        self.unit_call = None

        async def load_unit_report(db, org_id, **kwargs):
            # The real loader needs PostgreSQL models; tests/test_asset_unit_reports_db.py covers it end to end.
            self.unit_call = kwargs
            return self.unit_payload
        namespace = dict(globals(), router=APIRouter(), get_db=get_db, get_token_data=get_token_data,
                         get_zone_ids_for_user=get_zone_ids_for_user, AsyncSession=object,
                         load_unit_report=load_unit_report, READ_ROLES={"admin", "director", "hr", "zone_manager"})
        source = Path(__file__).resolve().parents[1] / "routers" / "reports.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        names = {"EmployeeAssetReportRequest", "reconciliation_csv", "generate_employee_asset_report"}
        tree.body = [node for node in tree.body if getattr(node, "name", "") in names]
        exec(compile(tree, str(source), "exec"), namespace)
        app = FastAPI()
        app.include_router(namespace["router"], prefix="/api/reports")
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        def add(cls, n, **values):
            self.session.add(cls(id=uid(n), org_id=uid(1), **values))
        add(Zone, 10, zone_name="North")
        add(Zone, 11, zone_name="South")
        add(Region, 20, zone_id=uid(10), region_name="Arusha")
        add(Region, 21, zone_id=uid(10), region_name="Moshi")
        add(Region, 22, zone_id=uid(11), region_name="South Region")
        add(Site, 25, site_name="Site A")
        for n, name in [(40,"Uniform"),(41,"Cap"),(42,"Radio")]:
            add(InventoryItem,n,item_name=name)
        for n, region, status in [(30,20,"active"),(31,20,"rehired"),(32,21,"active"),
                                   (33,20,"active"),(34,20,"inactive"),(35,22,"active"),
                                   (36,20,"active"),(37,20,"inactive"),(38,20,"terminated"),(39,20,"inactive")]:
            add(Employee,n,employee_id=f"EMP{n}",guard_no=f"G{n}",first_name="Test",
                last_name=str(n),phone_1="0712345678",region_id=uid(region),
                current_site_id=uid(25),employment_status=status)
        self.counter=100
        def issue(employee,item,quantity=1,returned=0,status="active",return_status="pending",**extra):
            self.counter+=1
            add(InventoryIssuance,self.counter,issued_to_id=uid(employee),item_id=uid(item),
                quantity_issued=quantity,quantity_returned=returned,status=status,
                return_status=return_status,issued_to_type=extra.get("issued_to_type","employee"),
                absconded=extra.get("absconded",False),issue_date=date(2026,1,15))
        issue(30,40,3,1,status="partially_returned")
        issue(30,40,1)  # aggregate without counting the employee twice
        issue(31,40); issue(31,41)
        issue(32,41,2)
        issue(33,40,1,1,status="fully_returned")  # stale pending return_status
        issue(33,41,status="lost")
        issue(33,40,return_status="absconded",absconded=True)
        issue(33,42)  # holds only an unselected item
        issue(34,40); issue(35,40)
        issue(33,40,issued_to_type="site")
        issue(38,42)  # inactive with an outstanding unselected asset still qualifies
        issue(39,40,1,1,status="fully_returned")  # inactive with returned assets only is excluded
        self.session.commit()

    async def asyncTearDown(self):
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    async def report(self, **changes):
        return await self.client.post("/api/reports/employee-assets", json={
            "zone_id":str(uid(10)), "item_ids":[str(uid(40)),str(uid(41))], **changes})

    async def test_any_selected_item_missing_cells_and_summary(self):
        response=await self.report()
        self.assertEqual(response.status_code,200,response.text)
        data=response.json()
        self.assertEqual([e["employee_id"] for e in data["employees"]],[str(uid(n)) for n in [31,30,34,32,33,36,38]])
        by_id={e["employee_id"]:e for e in data["employees"]}
        a,b=by_id[str(uid(30))],by_id[str(uid(31))]
        self.assertEqual(a["assets"][str(uid(40))]["quantity"],3)
        self.assertEqual(a["assets"][str(uid(41))],{"item_name":"Cap","has_asset":False,"quantity":0,"issue_date":None})
        self.assertEqual((a["assets_held_count"],a["assets_missing_count"]),(1,1))
        self.assertTrue(all(item["has_asset"] for item in b["assets"].values()))
        self.assertEqual(data["summary"]["total_employees"],7)
        self.assertEqual([(x["employees_with_item"],x["total_outstanding_qty"]) for x in data["summary"]["per_item"]],[(3,5),(2,3)])

    async def test_active_without_assets_and_inactive_with_assets_only(self):
        data=(await self.report()).json()
        by_id={e["employee_id"]:e for e in data["employees"]}
        self.assertIn(str(uid(36)),by_id)  # active with no issuances
        self.assertIn(str(uid(34)),by_id)  # inactive holding a selected item
        self.assertIn(str(uid(38)),by_id)  # terminated holding an unselected item
        self.assertNotIn(str(uid(37)),by_id)  # inactive with no assets
        self.assertNotIn(str(uid(39)),by_id)  # inactive, all assets returned
        counts=[e["assets_held_count"] for e in data["employees"]]
        first_zero=counts.index(0)
        self.assertTrue(all(count==0 for count in counts[first_zero:]))
        response=await self.report(format="csv")
        rows=list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
        self.assertEqual(rows[-1][6:],["No","No","0","2"])

    async def test_region_narrows_and_region_only_works(self):
        for zone in [str(uid(10)),None]:
            response=await self.report(zone_id=zone,region_id=str(uid(21)))
            self.assertEqual(response.status_code,200)
            self.assertEqual([e["employee_id"] for e in response.json()["employees"]],[str(uid(32))])
        self.assertEqual((await self.report(region_id=str(uid(22)))).status_code,400)

    async def test_scope_rejects_outside_zone_and_region(self):
        self.allowed=[uid(10)]
        self.token["role"]="zone_manager"
        self.assertEqual((await self.report()).status_code,200)
        self.assertEqual((await self.report(zone_id=str(uid(11)))).status_code,403)
        self.assertEqual((await self.report(zone_id=None,region_id=str(uid(22)))).status_code,403)
        self.allowed=[]
        self.assertEqual((await self.report()).status_code,403)

    async def test_empty_summary_includes_zero_items(self):
        response=await self.report(region_id=str(uid(21)),item_ids=[str(uid(42))])
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertEqual([e["employee_id"] for e in data["employees"]],[str(uid(32))])
        self.assertEqual(data["employees"][0]["assets_held_count"],0)
        self.assertEqual(data["summary"]["per_item"][0]["total_outstanding_qty"],0)
        self.assertEqual(data["summary"]["per_item"][0]["employees_with_item"],0)

    async def test_csv_dynamic_columns_and_escaping(self):
        self.session.get(Employee,uid(30)).first_name='=SUM(1,2)'
        self.session.commit()
        response=await self.report(format="csv")
        self.assertEqual(response.status_code,200)
        rows=list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
        self.assertEqual(rows[0],["Guard No","Name","Phone","Region","Zone","Site","Uniform","Cap","Total Held","Total Missing"])
        row=next(row for row in rows[1:] if row[0]=="G30")
        self.assertEqual(row[6:],["Yes - 3","No","1","1"])
        self.assertTrue(row[1].startswith("'="))
        self.assertIn('reconciliation-north-',response.headers['content-disposition'])

    async def test_validation_and_deduplication(self):
        for changes in [{"item_ids":[]},{"zone_id":None},{"zone_id":"bad"},{"format":"pdf"}]:
            self.assertEqual((await self.report(**changes)).status_code,422)
        self.assertEqual((await self.report(item_ids=[str(uid(999))])).status_code,404)
        response=await self.report(item_ids=[str(uid(40)),str(uid(40))])
        self.assertEqual(len(response.json()["filters_used"]["items"]),1)

    async def test_site_manager_is_denied_before_anything_is_read(self):
        self.token["role"]="site_manager"
        self.allowed=None  # what get_zone_ids_for_user returns for that role: full access
        self.assertEqual((await self.report()).status_code,403)
        self.assertEqual((await self.report(format="csv")).status_code,403)
        self.assertIsNone(self.unit_call)

    async def test_unit_codes_sections_summary_and_csv(self):
        # Cap (41) is individually tracked: employee 30 holds one unit; 34 (inactive) and 36 hold none in the rows.
        self.unit_payload={
            "individual_item_ids":[uid(41)],
            "held":{(uid(30),uid(41)):{"units":[{"code":"CAP-ARU-0001","size":"L"},{"code":"CAP-ARU-0002","size":None}],
                                       "issue_date":date(2026,2,1)}},
            "former_employees":[{"employee_id":str(uid(34)),"employee_code":"EMP34","guard_no":"G34","first_name":"Test",
                                 "last_name":"34","phone_1":"0712345678","employment_status":"inactive",
                                 "region_name":"Arusha","zone_name":"North",
                                 "units":[{"unit_id":"u1","unit_code":"CAP-ARU-0003","item_id":str(uid(41)),"item_name":"Cap",
                                           "size":"M","issue_date":"2026-01-02"}]}],
            "lost_absconded":[{"unit_id":"u2","unit_code":"CAP-ARU-0004","item_id":str(uid(41)),"item_name":"Cap","size":None,
                               "status":"lost","holder_type":None,"holder_name":None,"store_name":"Store A",
                               "region_name":"Arusha","zone_name":"North","issue_date":None,"event_date":"2026-03-01"},
                              {"unit_id":"u3","unit_code":"CAP-ARU-0005","item_id":str(uid(41)),"item_name":"Cap","size":None,
                               "status":"absconded","holder_type":"employee","holder_name":"=Evil","store_name":"Store A",
                               "region_name":"Arusha","zone_name":"North","issue_date":"2026-01-05","event_date":"2026-03-02"}],
        }
        data=(await self.report()).json()
        by_id={e["employee_id"]:e for e in data["employees"]}
        cap=by_id[str(uid(30))]["assets"][str(uid(41))]
        self.assertEqual((cap["has_asset"],cap["quantity"],cap["issue_date"]),(True,2,"2026-02-01"))
        self.assertEqual([u["code"] for u in cap["unit_codes"]],["CAP-ARU-0001","CAP-ARU-0002"])
        self.assertNotIn("unit_codes",by_id[str(uid(30))]["assets"][str(uid(40))])  # bulk entries keep their old shape
        self.assertEqual(by_id[str(uid(31))]["assets"][str(uid(41))]["quantity"],0)  # an individual item ignores count issuances
        cap_summary=data["summary"]["per_item"][1]
        self.assertEqual((cap_summary["tracking_mode"],cap_summary["former_employee_units"],cap_summary["lost_units"],
                          cap_summary["absconded_units"]),("individual",1,1,1))
        self.assertEqual(data["summary"]["per_item"][0]["tracking_mode"],"bulk")
        self.assertEqual(len(data["former_employee_units"]),1)
        self.assertEqual(len(data["lost_absconded_units"]),2)
        # Only active/rehired employees' units are requested for the main rows; zone/region are passed through.
        self.assertEqual(set(self.unit_call["active_employee_ids"]),{uid(n) for n in (30,31,32,33,36)})
        self.assertEqual(self.unit_call["zone_id"],uid(10))
        rows=list(csv.reader(io.StringIO((await self.report(format="csv")).text.lstrip("﻿"))))
        row=next(r for r in rows if r[0]=="G30")
        self.assertEqual(row[6:],["Yes - 3","Yes - 2: CAP-ARU-0001 (L), CAP-ARU-0002","2","0"])
        titles=[r[0] for r in rows if len(r)==1]
        self.assertEqual(titles,["Issued to former employees","Lost and absconded units"])
        former=next(r for r in rows if r and r[0]=="G34" and len(r)==7)
        self.assertEqual(former[6],"Cap: CAP-ARU-0003 (M)")
        absconded=next(r for r in rows if r and r[0]=="CAP-ARU-0005")
        self.assertEqual(absconded[4],"'=Evil")  # formula injection is neutralised in the new sections too

    async def test_cross_tenant_records_are_excluded(self):
        self.session.get(Employee,uid(30)).org_id=uid(99)
        self.session.get(InventoryIssuance,uid(104)).org_id=uid(99)
        self.session.commit()
        data=(await self.report()).json()
        self.assertNotIn(str(uid(30)),[row["employee_id"] for row in data["employees"]])
        self.session.get(InventoryItem,uid(40)).org_id=uid(99)
        self.session.commit()
        self.assertEqual((await self.report()).status_code,404)

if __name__ == "__main__":
    unittest.main()
