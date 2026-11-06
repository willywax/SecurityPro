"""Offline rules for issuing/returning individually tracked units (Phase 2): no server, no database."""
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from utils.asset_units import (
    ISSUE_ROLES,
    clean_codes,
    compute_cross_region,
    derive_item_numbers,
    ensure_date_not_future,
    ensure_issuable,
    ensure_return_date_valid,
    map_return_condition,
    require_abscond_role,
    require_issue_role,
)


def _status(exc_info) -> int:
    return exc_info.value.status_code


# ── return condition mapping ──────────────────────────────────────────────────

@pytest.mark.parametrize("condition,expected", [
    ("good", ("in_store", "good", "returned")),
    ("fair", ("in_store", "fair", "returned")),
    ("poor", ("damaged", "poor", "returned")),
    ("damaged", ("damaged", "poor", "returned")),
    ("lost", ("lost", None, "marked_lost")),
])
def test_return_condition_mapping(condition, expected):
    assert map_return_condition(condition) == expected


@pytest.mark.parametrize("condition,expected", [
    ("good", ("in_store", "good", "recovered")),
    ("fair", ("in_store", "fair", "recovered")),
    ("poor", ("damaged", "poor", "recovered")),
    ("damaged", ("damaged", "poor", "recovered")),
])
def test_recovery_uses_same_mapping_with_recovered_event(condition, expected):
    assert map_return_condition(condition, recovery=True) == expected


def test_recovered_unit_cannot_be_reported_lost():
    with pytest.raises(HTTPException) as exc:
        map_return_condition("lost", recovery=True)
    assert _status(exc) == 400


@pytest.mark.parametrize("condition", ["shiny", "", "GOOD", "broken"])
def test_unknown_return_condition_is_400(condition):
    with pytest.raises(HTTPException) as exc:
        map_return_condition(condition)
    assert _status(exc) == 400


# ── issuable ──────────────────────────────────────────────────────────────────

def _unit(status):
    return SimpleNamespace(status=status)


def test_issuable_passes_when_all_in_store():
    ensure_issuable({"A-1": _unit("in_store"), "A-2": _unit("in_store")}, ["A-1", "A-2"])


def test_issuable_409_names_every_offending_code():
    units = {"A-1": _unit("in_store"), "A-2": _unit("issued"), "A-3": _unit("damaged")}
    with pytest.raises(HTTPException) as exc:
        ensure_issuable(units, ["A-1", "A-2", "A-3"])
    assert _status(exc) == 409
    assert "A-2 (issued)" in exc.value.detail and "A-3 (damaged)" in exc.value.detail and "A-1" not in exc.value.detail


@pytest.mark.parametrize("status", ["issued", "damaged", "lost", "absconded"])
def test_only_in_store_units_are_issuable(status):
    with pytest.raises(HTTPException) as exc:
        ensure_issuable({"A-1": _unit(status)}, ["A-1"])
    assert _status(exc) == 409


def test_unknown_codes_are_404_and_named():
    with pytest.raises(HTTPException) as exc:
        ensure_issuable({"A-1": _unit("in_store")}, ["A-1", "A-9"])
    assert _status(exc) == 404 and "A-9" in exc.value.detail


# ── codes ─────────────────────────────────────────────────────────────────────

def test_clean_codes_strips_and_uppercases():
    assert clean_codes([" rif-dsm-0001 ", "RIF-DSM-0002"]) == ["RIF-DSM-0001", "RIF-DSM-0002"]


@pytest.mark.parametrize("raw", [[], ["A", "A"], ["A", " a "], ["A", ""], ["A", "   "]])
def test_clean_codes_rejects_empty_blank_and_duplicates(raw):
    with pytest.raises(HTTPException) as exc:
        clean_codes(raw)
    assert _status(exc) == 400


def test_clean_codes_limit():
    with pytest.raises(HTTPException) as exc:
        clean_codes([f"C{i}" for i in range(11)], limit=10)
    assert _status(exc) == 400


# ── dates ─────────────────────────────────────────────────────────────────────

TODAY = date(2026, 11, 6)


def test_issue_date_today_and_past_are_fine_and_far_future_is_rejected():
    ensure_date_not_future(TODAY, "Issue date", TODAY)
    ensure_date_not_future(date(2020, 1, 1), "Issue date", TODAY)
    with pytest.raises(HTTPException) as exc:
        ensure_date_not_future(date(2026, 11, 8), "Issue date", TODAY)
    assert _status(exc) == 400


def test_client_local_date_one_day_ahead_of_utc_is_tolerated():
    ensure_date_not_future(date(2026, 11, 7), "Issue date", TODAY)   # Tanzania is UTC+3 (KI-19)


def test_return_date_must_not_precede_issue_date():
    ensure_return_date_valid(date(2026, 11, 5), date(2026, 11, 5), "X-1", TODAY)
    ensure_return_date_valid(date(2026, 11, 6), None, "X-1", TODAY)
    with pytest.raises(HTTPException) as exc:
        ensure_return_date_valid(date(2026, 11, 4), date(2026, 11, 5), "X-1", TODAY)
    assert _status(exc) == 400 and "X-1" in exc.value.detail


def test_return_date_cannot_be_in_the_future():
    with pytest.raises(HTTPException) as exc:
        ensure_return_date_valid(date(2026, 11, 20), date(2026, 11, 5), "X-1", TODAY)
    assert _status(exc) == 400


# ── cross-region flag ─────────────────────────────────────────────────────────

def test_cross_region_is_true_only_when_both_known_and_different():
    a, b = uuid4(), uuid4()
    assert compute_cross_region(a, b) is True
    assert compute_cross_region(a, a) is False
    assert compute_cross_region(None, b) is False      # central (regionless) store is never cross-region
    assert compute_cross_region(a, None) is False
    assert compute_cross_region(None, None) is False


# ── derived counts ────────────────────────────────────────────────────────────

def test_derived_numbers_and_registered_equals_sum_of_unit_counts():
    counts = {"in_store": 5, "issued": 3, "damaged": 2, "lost": 1, "absconded": 4, "written_off": 6}
    d = derive_item_numbers(counts, owned_value=1000.0)
    assert d["current_count"] == 10                    # in_store + issued + damaged
    assert d["issued_count"] == 3 and d["available_count"] == 5 and d["written_off_count"] == 6
    assert d["registered_count"] == 21 == sum(d["unit_counts"].values())
    assert d["unit_counts"]["lost"] == 1 and d["unit_counts"]["absconded"] == 4   # explicit, not folded into anything
    assert d["total_value"] == 1000.0


def test_derived_numbers_zero_fills_missing_statuses():
    d = derive_item_numbers({"in_store": 2})
    assert d["unit_counts"] == {"in_store": 2, "issued": 0, "damaged": 0, "lost": 0, "absconded": 0, "written_off": 0}
    assert d["registered_count"] == 2 and d["current_count"] == 2


def test_derived_numbers_of_an_item_without_units_are_zero():
    d = derive_item_numbers({})
    assert d["registered_count"] == 0 and d["current_count"] == 0 and d["total_value"] == 0.0


# ── roles ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("role", ["admin", "director", "hr", "zone_manager"])
def test_issue_roles_include_zone_manager(role):
    require_issue_role(role)
    assert role in ISSUE_ROLES


@pytest.mark.parametrize("role", ["site_manager", "guard", ""])
def test_site_manager_and_unknown_roles_cannot_issue(role):
    with pytest.raises(HTTPException) as exc:
        require_issue_role(role)
    assert _status(exc) == 403


@pytest.mark.parametrize("role", ["admin", "director", "hr"])
def test_abscond_allowed_for_broad_tier(role):
    require_abscond_role(role)


@pytest.mark.parametrize("role", ["zone_manager", "site_manager", ""])
def test_zone_manager_cannot_abscond(role):
    with pytest.raises(HTTPException) as exc:
        require_abscond_role(role)
    assert _status(exc) == 403
