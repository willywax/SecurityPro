"""Offline tests for the pure parts of utils/asset_unit_reports.py (no database, no server)."""
from datetime import date
from uuid import uuid4

from utils.asset_unit_reports import (
    code_sort_key, format_unit_cell, group_unit_codes, statuses_for_return_filter, unit_csv_sections,
)


def test_code_sort_key_is_numeric_on_the_serial():
    codes = ["RIF-DSM-10000", "RIF-DSM-9999", "RIF-DSM-0002", "RIF-ARU-0001", "RIF-DSM-0001"]
    assert sorted(codes, key=code_sort_key) == [
        "RIF-ARU-0001", "RIF-DSM-0001", "RIF-DSM-0002", "RIF-DSM-9999", "RIF-DSM-10000"]
    assert code_sort_key("") == ("", 0, "")            # never raises on odd input


def test_group_unit_codes_by_holder_and_item():
    e1, e2, rifle, baton = uuid4(), uuid4(), uuid4(), uuid4()
    rows = [
        {"holder_id": e1, "item_id": rifle, "unit_code": "RIF-DSM-0010", "size": None, "issue_date": date(2026, 3, 1)},
        {"holder_id": e1, "item_id": rifle, "unit_code": "RIF-DSM-0002", "size": "L", "issue_date": date(2026, 1, 5)},
        {"holder_id": e1, "item_id": baton, "unit_code": "BAT-DSM-0001", "size": None, "issue_date": None},
        {"holder_id": e2, "item_id": rifle, "unit_code": "RIF-ARU-0001", "size": "M", "issue_date": date(2026, 2, 1)},
    ]
    grouped = group_unit_codes(rows)
    assert set(grouped) == {(e1, rifle), (e1, baton), (e2, rifle)}
    assert [u["code"] for u in grouped[(e1, rifle)]["units"]] == ["RIF-DSM-0002", "RIF-DSM-0010"]   # sorted
    assert grouped[(e1, rifle)]["issue_date"] == date(2026, 1, 5)                                   # earliest date
    assert grouped[(e1, baton)]["issue_date"] is None
    assert grouped[(e2, rifle)]["units"] == [{"code": "RIF-ARU-0001", "size": "M"}]
    assert group_unit_codes([]) == {}


def test_format_unit_cell():
    assert format_unit_cell([]) == ""
    assert format_unit_cell([{"code": "RIF-DSM-0001", "size": "L"}, {"code": "RIF-DSM-0002", "size": None}]) == \
        "RIF-DSM-0001 (L), RIF-DSM-0002"


def test_statuses_for_return_filter():
    assert statuses_for_return_filter("active") == ["issued"]
    assert statuses_for_return_filter("all") == ["issued"]          # outstanding units only, never in-store ones
    assert statuses_for_return_filter(None) == ["issued"]
    assert statuses_for_return_filter("returned") == []
    assert statuses_for_return_filter("lost") == ["lost"]
    assert statuses_for_return_filter("absconded") == ["absconded"]
    # the issuance `status` filter only matches 'active'; units have no partially/fully returned states
    assert statuses_for_return_filter("all", "active") == ["issued"]
    assert statuses_for_return_filter("all", "all") == ["issued"]
    assert statuses_for_return_filter("all", "partially_returned") == []
    assert statuses_for_return_filter("all", "fully_returned") == []


def test_unit_csv_sections_skip_empty_and_shape_rows():
    assert unit_csv_sections({}) == []                                         # reports without individual items are unchanged
    assert unit_csv_sections({"former_employee_units": [], "lost_absconded_units": []}) == []
    report = {
        "former_employee_units": [{
            "guard_no": "G1", "first_name": "A", "last_name": "B", "phone_1": "0712", "employment_status": "resigned",
            "region_name": "Dar", "zone_name": "Coast",
            "units": [{"item_name": "Rifle", "unit_code": "RIF-DSM-0001", "size": "L"},
                      {"item_name": "Rifle", "unit_code": "RIF-DSM-0002", "size": None}],
        }],
        "lost_absconded_units": [{
            "unit_code": "RIF-DSM-0003", "item_name": "Rifle", "size": None, "status": "lost", "holder_name": None,
            "store_name": "Store A", "region_name": "Dar", "zone_name": "Coast", "event_date": "2026-03-01",
        }],
    }
    rows = unit_csv_sections(report)
    assert rows[0] == [] and rows[1] == ["Issued to former employees"]
    assert rows[3] == ["G1", "A B", "0712", "resigned", "Dar", "Coast", "Rifle: RIF-DSM-0001 (L); Rifle: RIF-DSM-0002"]
    assert rows[4] == [] and rows[5] == ["Lost and absconded units"]
    assert rows[7] == ["RIF-DSM-0003", "Rifle", "", "lost", "", "Store A", "Dar", "Coast", "2026-03-01"]
    assert len(rows) == 8
