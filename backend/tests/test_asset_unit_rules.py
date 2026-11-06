"""Offline rules for individually tracked asset units (no server, no database)."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from utils.asset_units import (
    ensure_can_switch_to_individual,
    ensure_count_based,
    ensure_replacement_allowed,
    ensure_write_off_allowed,
    format_unit_code,
    normalize_code,
    require_read_role,
    require_write_role,
)


def _status(exc_info) -> int:
    return exc_info.value.status_code


# ── codes ─────────────────────────────────────────────────────────────────────

def test_code_has_four_digit_serial():
    assert format_unit_code("RIF", "DSM", 1) == "RIF-DSM-0001"
    assert format_unit_code("RIF", "DSM", 9999) == "RIF-DSM-9999"


def test_serial_grows_to_five_digits_after_9999():
    assert format_unit_code("RIF", "DSM", 10000) == "RIF-DSM-10000"
    assert format_unit_code("RIF", "DSM", 123456) == "RIF-DSM-123456"


@pytest.mark.parametrize("raw,expected", [("rif", "RIF"), (" dsm ", "DSM"), ("ab", "AB"), ("ABCD", "ABCD"), (None, None)])
def test_normalize_code_accepts_2_to_4_letters(raw, expected):
    assert normalize_code(raw, "Code") == expected


@pytest.mark.parametrize("raw", ["A", "ABCDE", "AB1", "A-B", "", "  ", "12"])
def test_normalize_code_rejects_everything_else(raw):
    with pytest.raises(HTTPException) as exc:
        normalize_code(raw, "Code")
    assert _status(exc) == 400


# ── count-based flows ─────────────────────────────────────────────────────────

def test_count_flows_blocked_for_individual_items_with_409():
    with pytest.raises(HTTPException) as exc:
        ensure_count_based(SimpleNamespace(tracking_mode="individual"))
    assert _status(exc) == 409


def test_count_flows_unchanged_for_bulk_items():
    ensure_count_based(SimpleNamespace(tracking_mode="bulk"))
    ensure_count_based(SimpleNamespace())  # legacy objects without the attribute are bulk


# ── tracking-mode switch ──────────────────────────────────────────────────────

def _item(**kw):
    base = dict(current_count=0, issued_count=0, short_code="RIF")
    base.update(kw)
    return SimpleNamespace(**base)


def test_switch_to_individual_allowed_with_zero_stock_and_no_issuances():
    ensure_can_switch_to_individual(_item(), has_issuances=False)


@pytest.mark.parametrize("item,has_issuances", [
    (_item(current_count=3), False),
    (_item(issued_count=1), False),
    (_item(), True),
    (_item(short_code=None), False),
])
def test_switch_to_individual_refused(item, has_issuances):
    with pytest.raises(HTTPException) as exc:
        ensure_can_switch_to_individual(item, has_issuances)
    assert _status(exc) == 409


# ── replacement rule ──────────────────────────────────────────────────────────

def test_replacement_requires_written_off_latest_unreplaced_unit():
    ensure_replacement_allowed("written_off", is_latest_generation=True, already_replaced=False)


@pytest.mark.parametrize("status", ["in_store", "issued", "damaged", "lost", "absconded"])
def test_replacement_refused_unless_written_off(status):
    with pytest.raises(HTTPException) as exc:
        ensure_replacement_allowed(status, is_latest_generation=True, already_replaced=False)
    assert _status(exc) == 409


@pytest.mark.parametrize("latest,replaced", [(False, False), (True, True)])
def test_replacement_refused_when_superseded(latest, replaced):
    with pytest.raises(HTTPException) as exc:
        ensure_replacement_allowed("written_off", is_latest_generation=latest, already_replaced=replaced)
    assert _status(exc) == 409


# ── write-off rule ────────────────────────────────────────────────────────────

# Phase 2 deliberately widens the Phase 1 rule (which refused lost and absconded units): a lost or absconded
# unit can be written off once it is accepted as gone. An issued unit still cannot.
@pytest.mark.parametrize("status", ["in_store", "damaged", "lost", "absconded"])
def test_write_off_allowed_from_in_store_damaged_lost_and_absconded(status):
    assert ensure_write_off_allowed(status, "  Broken beyond repair  ") == "Broken beyond repair"


def test_write_off_refused_from_issued_with_return_first_message():
    with pytest.raises(HTTPException) as exc:
        ensure_write_off_allowed("issued", "A perfectly good reason")
    assert _status(exc) == 409
    assert "returned" in exc.value.detail


def test_write_off_refused_when_already_written_off():
    with pytest.raises(HTTPException) as exc:
        ensure_write_off_allowed("written_off", "A perfectly good reason")
    assert _status(exc) == 409


@pytest.mark.parametrize("reason", [None, "", "short", "         x         ", "123456789"])
def test_write_off_needs_reason_of_at_least_10_characters(reason):
    with pytest.raises(HTTPException) as exc:
        ensure_write_off_allowed("in_store", reason)
    assert _status(exc) == 400


# ── roles ─────────────────────────────────────────────────────────────────────

def test_roles():
    for role in ("admin", "director", "hr"):
        require_read_role(role)
        require_write_role(role)
    require_read_role("zone_manager")
    for role, check in [("zone_manager", require_write_role), ("site_manager", require_read_role),
                        ("site_manager", require_write_role), ("guard", require_read_role), ("", require_read_role)]:
        with pytest.raises(HTTPException) as exc:
            check(role)
        assert _status(exc) == 403
