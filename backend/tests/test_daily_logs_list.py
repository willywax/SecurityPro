"""List contract tests; opt-in integration checks use a read-only DB transaction.

Run integration checks with DAILY_LOGS_DB_TEST=1 against the configured database.
"""
import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession

from routers import daily_logs


@pytest.mark.parametrize("filters,expected", [
    ({}, "default"),
    ({"all_dates": True}, None),
    ({"date_from": date(2020, 1, 1)}, date(2020, 1, 1)),
    ({"date_to": date(2020, 1, 31)}, None),
    ({"log_date": date(2020, 1, 1)}, None),
])
def test_default_date_only_applies_without_explicit_dates(monkeypatch, filters, expected):
    impl = AsyncMock(return_value={"data": [], "total": 0, "page": 1, "total_pages": 0})
    monkeypatch.setattr(daily_logs, "list_impl", impl)
    asyncio.run(daily_logs.all_logs(db=object(), token_data={}, page=1, limit=25, **filters))
    actual = impl.await_args.args[5]
    if expected == "default":
        expected = datetime.now(timezone(timedelta(hours=3))).date() - timedelta(days=30)
    assert actual == expected


async def get_json(app, path, params=None):
    """Exercise FastAPI validation and response serialization without a live HTTP server."""
    messages = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(message):
        messages.append(message)
    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
        "query_string": urlencode(params or {}).encode(), "root_path": "", "headers": [],
        "client": ("127.0.0.1", 1), "server": ("test", 80),
    }, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, json.loads(body)


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 51}, {"page": 0}, {"date_from": "invalid"}])
def test_invalid_pagination_and_dates_are_rejected(params):
    app = FastAPI()
    app.include_router(daily_logs.router, prefix="/api")
    app.dependency_overrides[daily_logs.get_db] = lambda: None
    app.dependency_overrides[daily_logs.get_token_data] = lambda: {}
    status, _ = asyncio.run(get_json(app, "/api/daily-logs", params))
    assert status == 422


@pytest.mark.skipif(os.getenv("DAILY_LOGS_DB_TEST") != "1", reason="Opt-in read-only database test")
def test_live_list_counts_filters_scoping_and_detail():
    asyncio.run(check_live_list())


async def check_live_list():
    from db.base import Base  # Register every related mapper.
    from db.session import engine
    statements = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            org = (await connection.execute(text("SELECT id FROM organizations LIMIT 1"))).scalar_one()
            claims = {"org_id": str(org), "sub": str(uuid4()), "role": "admin"}
            async with AsyncSession(bind=connection) as db:
                async def session():
                    yield db
                app = FastAPI()
                app.include_router(daily_logs.router, prefix="/api")
                app.dependency_overrides[daily_logs.get_db] = session
                app.dependency_overrides[daily_logs.get_token_data] = lambda: claims
                async def request(params=None, path="/api/daily-logs"):
                    status, body = await get_json(app, path, params)
                    assert status == 200, body
                    return body

                # Compare all summaries with independent aggregates, including logs
                # with multiple incidents, no attendance, or no incidents.
                expected = (await db.execute(text("""
                    SELECT dl.id, dl.site_id, dl.zone_id, dl.log_date, dl.log_status,
                      (SELECT COUNT(*) FROM daily_log_attendance a WHERE a.log_id=dl.id AND a.org_id=dl.org_id) AS guards,
                      (SELECT COUNT(*) FROM daily_log_attendance a WHERE a.log_id=dl.id AND a.org_id=dl.org_id AND a.morning_status='present') AS morning,
                      (SELECT COUNT(*) FROM daily_log_attendance a WHERE a.log_id=dl.id AND a.org_id=dl.org_id AND a.evening_status='present') AS evening,
                      (SELECT COUNT(*) FROM daily_log_incidents i WHERE i.log_id=dl.id AND i.org_id=dl.org_id) AS incidents
                    FROM daily_logs dl WHERE dl.org_id=:org
                    ORDER BY dl.log_date DESC, dl.id DESC
                """), {"org": org})).mappings().all()
                assert expected, "Integration database needs existing daily logs"
                statements.clear()
                first = await request({"all_dates": "true", "limit": 50})
                assert len(statements) == 2, "List query count must not grow with row count"
                assert set(first) == {"data", "total", "page", "total_pages"}
                assert first["total"] == len(expected)
                assert first["total_pages"] == (len(expected) + 49) // 50
                assert len(first["data"]) == min(50, len(expected))
                for row, exp in zip(first["data"], expected):
                    assert row["id"] == str(exp["id"])
                    assert row["guard_count"] == row["total_guards"] == exp["guards"]
                    assert row["morning_present"] == exp["morning"]
                    assert row["evening_present"] == exp["evening"]
                    assert row["present_count"] == exp["morning"] + exp["evening"]
                    assert row["incident_count"] == exp["incidents"]
                    assert "attendance" not in row and "incidents" not in row
                second = await request({"all_dates": "true", "limit": 50, "page": 2})
                assert [r["id"] for r in second["data"]] == [str(r["id"]) for r in expected[50:100]]
                empty = await request({"all_dates": "true", "page": len(expected) + 1})
                assert not empty["data"] and empty["total"] == len(expected)
                default = await request()
                cutoff = datetime.now(timezone(timedelta(hours=3))).date() - timedelta(days=30)
                assert default["total"] == sum(r["log_date"] >= cutoff for r in expected)
                assert len(default["data"]) <= 25
                sample = expected[0]
                cases = [
                    ({"site_id": str(sample["site_id"])}, lambda r: r["site_id"] == sample["site_id"]),
                    ({"log_status": "pending"}, lambda r: r["log_status"] != "complete"),
                    ({"log_date": str(sample["log_date"])}, lambda r: r["log_date"] == sample["log_date"]),
                    ({"date_to": str(sample["log_date"] - timedelta(days=30))}, lambda r: r["log_date"] <= sample["log_date"] - timedelta(days=30)),
                ]
                if sample["zone_id"]:
                    cases.append(({"zone_id": str(sample["zone_id"])}, lambda r: r["zone_id"] == sample["zone_id"]))
                for params, predicate in cases:
                    body = await request({"all_dates": "true", **params})
                    assert body["total"] == sum(predicate(r) for r in expected)
                site_rows = await request(path=f"/api/daily-logs/sites/{sample['site_id']}")
                assert len(site_rows) == sum(r["site_id"] == sample["site_id"] for r in expected)
                by_id = {str(r["id"]): r for r in expected}
                for row in site_rows:
                    exp = by_id[row["id"]]
                    assert row["total_guards"] == exp["guards"]
                    assert row["present_count"] == exp["morning"] + exp["evening"]
                    assert row["incident_count"] == exp["incidents"]
                detail = await request(path=f"/api/daily-logs/{sample['id']}")
                assert len(detail["attendance"]) == sample["guards"]
                assert len(detail["incidents"]) == sample["incidents"]

                claims["role"] = "zone_manager"
                no_zones = await request({"all_dates": "true"})
                assert no_zones["total"] == 0 and not no_zones["data"]
                assignments = (await db.execute(text("SELECT user_id, zone_id FROM user_zone_assignments WHERE org_id=:org AND status='active'"), {"org": org})).all()
                if assignments:
                    assigned_user = assignments[0].user_id
                    allowed = {a.zone_id for a in assignments if a.user_id == assigned_user}
                    claims["sub"] = str(assigned_user)
                    scoped = await request({"all_dates": "true"})
                    assert scoped["total"] == sum(r["zone_id"] in allowed for r in expected)
                    assert all(r["zone_id"] in {str(z) for z in allowed} for r in scoped["data"])
                    inaccessible = next((r for r in expected if r["zone_id"] not in allowed), None)
                    if inaccessible:
                        status, _ = await get_json(app, f"/api/daily-logs/{inaccessible['id']}")
                        assert status == 403
                claims.update(org_id=str(uuid4()), role="admin")
                other_org = await request({"all_dates": "true"})
                assert other_org["total"] == 0 and not other_org["data"]
                status, _ = await get_json(app, f"/api/daily-logs/{sample['id']}")
                assert status == 404
                print("Verified pagination, date/status/site/zone filters, summary/detail counts, constant query count, and tenant isolation.")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", capture)
        await engine.dispose()
