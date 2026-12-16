"""Offline rules for bulk SMS: phone normalisation, dedupe, segments, placeholders, grouping."""
import pytest

from utils.sms import (
    chunked, count_segments, dedupe_by_phone, group_by_text, mask_phone, normalize_phone, render, used_placeholders,
)


@pytest.mark.parametrize("raw,expected", [
    ("0712345678", "255712345678"),
    ("+255712345678", "255712345678"),
    ("255712345678", "255712345678"),
    ("712345678", "255712345678"),
    ("0612 345 678", "255612345678"),
    ("+255-754-123-456", "255754123456"),
    ("(0)712345678", "255712345678"),  # brackets are ignored
    ("+255 0712345678", None),       # trunk 0 after the country code
    ("0222123456", None),            # landline prefix 2
    ("812345678", None),             # not 6/7
    ("+254712345678", None),         # Kenya
    ("254712345678", None),
    ("07123456789", None),           # too long
    ("071234567", None),             # too short
    ("2557123456789", None),
    ("abc", None),
    ("", None),
    (None, None),
    ("   ", None),
    ("+0712345678", None),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_dedupe_keeps_first_and_counts():
    kept, dup = dedupe_by_phone([("1", "employee"), ("2", "client"), ("1", "manual"), ("1", "x")])
    assert kept == [("1", "employee"), ("2", "client")]
    assert dup == 2


def test_mask_phone_hides_middle():
    assert mask_phone("255712345678") == "2557XXXXX678"
    assert mask_phone(None) == "***"


@pytest.mark.parametrize("text,segments,unicode_", [
    ("", 0, False),
    ("a" * 160, 1, False),
    ("a" * 161, 2, False),
    ("a" * 306, 2, False),
    ("a" * 307, 3, False),
    ("{" * 80, 1, False),             # extension chars cost 2 septets: 160
    ("{" * 81, 2, False),
    ("€" + "a" * 159, 2, False),      # 161 septets
    ("ü" * 160, 1, False),            # in the GSM basic table
    ("é" * 70, 1, False),
    ("ç" * 70, 1, True),              # lowercase ç is not GSM-7
    ("ç" * 71, 2, True),
    ("ç" * 134, 2, True),
    ("ç" * 135, 3, True),
    ("😀" * 35, 1, True),             # 70 UTF-16 code units
    ("😀" * 36, 2, True),
])
def test_count_segments(text, segments, unicode_):
    info = count_segments(text)
    assert (info.segments, info.is_unicode) == (segments, unicode_)


def test_render_placeholders():
    template = "Hi {first_name} ({guard_no}) at {site_name}, {zone_name}. Keep {unknown} and {}."
    out = render(template, {"first_name": "Asha", "guard_no": "G0012", "site_name": "Bank HQ", "zone_name": "Dar"})
    assert out == "Hi Asha (G0012) at Bank HQ, Dar. Keep {unknown} and {}."


def test_render_missing_values_are_blank():
    assert render("Hi {first_name}{guard_no}!", {"first_name": None}) == "Hi !"
    assert used_placeholders("{site_name} {first_name}") == ["first_name", "site_name"]


def test_group_identical_texts_share_one_group():
    groups = group_by_text([("A", 1), ("B", 2), ("A", 3), ("C", 4), ("B", 5)])
    assert list(groups.items()) == [("A", [1, 3]), ("B", [2, 5]), ("C", [4])]


def test_chunked():
    assert chunked(list(range(5)), 2) == [[0, 1], [2, 3], [4]]
