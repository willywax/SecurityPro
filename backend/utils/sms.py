"""Pure SMS helpers: phone normalisation, dedupe, segment counting, placeholder rendering, grouping.

No database or network access here, so everything is unit-tested offline (tests/test_sms_rules.py).
"""
import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, TypeVar

# ---------------------------------------------------------------- phones

_TZ_MOBILE = re.compile(r"^[67]\d{8}$")  # subscriber part after 255 / leading 0
_STRIP = re.compile(r"[\s\-().]")


def normalize_phone(raw: Optional[str]) -> Optional[str]:
    """Return a Tanzanian mobile number as 255XXXXXXXXX, or None when it is not one.

    Accepts 0712345678, +255712345678, 255712345678 and 712345678 (spaces, dashes, dots and
    brackets are ignored). Rejects everything else, including other country codes and landlines.
    """
    if raw is None:
        return None
    value = _STRIP.sub("", str(raw))
    if not value:
        return None
    if value.startswith("+"):
        value = value[1:]
        if not value.startswith("255"):
            return None
    if not value.isdigit():
        return None
    if value.startswith("255") and len(value) == 12:
        local = value[3:]
    elif value.startswith("0") and len(value) == 10:
        local = value[1:]
    elif len(value) == 9:
        local = value
    else:
        return None
    return "255" + local if _TZ_MOBILE.match(local) else None


T = TypeVar("T")


def dedupe_by_phone(items: Iterable[Tuple[str, T]]) -> Tuple[List[Tuple[str, T]], int]:
    """Keep the first item per phone (input order = priority). Returns (kept, duplicate_count)."""
    seen = set()
    kept: List[Tuple[str, T]] = []
    duplicates = 0
    for phone, item in items:
        if phone in seen:
            duplicates += 1
            continue
        seen.add(phone)
        kept.append((phone, item))
    return kept, duplicates


def mask_phone(phone: Optional[str]) -> str:
    """For logs: 255712345678 -> 2557XXXXX678."""
    if not phone or len(phone) < 7:
        return "***"
    return phone[:4] + "X" * (len(phone) - 7) + phone[-3:]


# ---------------------------------------------------------------- segments

# GSM 03.38 default alphabet and the extension table (extension chars cost 2 septets).
_GSM_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
_GSM_EXTENDED = set("^{}\\[~]|€\f")


@dataclass(frozen=True)
class SegmentInfo:
    segments: int
    units: int  # septets for GSM-7, UTF-16 code units for Unicode
    is_unicode: bool


def count_segments(text: str) -> SegmentInfo:
    """GSM-7: 160 in one part, 153 per part when concatenated. Unicode (UCS-2): 70 / 67."""
    if not text:
        return SegmentInfo(0, 0, False)
    if all(ch in _GSM_BASIC or ch in _GSM_EXTENDED for ch in text):
        units = sum(2 if ch in _GSM_EXTENDED else 1 for ch in text)
        single, multi, is_unicode = 160, 153, False
    else:
        units = len(text.encode("utf-16-le")) // 2  # emoji count as 2 code units
        single, multi, is_unicode = 70, 67, True
    segments = 1 if units <= single else -(-units // multi)
    return SegmentInfo(segments, units, is_unicode)


# ---------------------------------------------------------------- placeholders

PLACEHOLDERS = ("first_name", "guard_no", "site_name", "zone_name")


def render(template: str, context: Dict[str, Optional[str]]) -> str:
    """Replace only the known placeholders; unknown braces are left exactly as typed."""
    out = template
    for key in PLACEHOLDERS:
        token = "{" + key + "}"
        if token in out:
            out = out.replace(token, (context.get(key) or "").strip())
    return out


def used_placeholders(template: str) -> List[str]:
    return [key for key in PLACEHOLDERS if "{" + key + "}" in template]


def group_by_text(items: Sequence[Tuple[str, T]]) -> "OrderedDict[str, List[T]]":
    """(rendered_text, item) pairs -> {text: [items]} so identical texts share one provider request."""
    groups: "OrderedDict[str, List[T]]" = OrderedDict()
    for text, item in items:
        groups.setdefault(text, []).append(item)
    return groups


def chunked(items: Sequence[T], size: int) -> List[Sequence[T]]:
    return [items[i:i + size] for i in range(0, len(items), size)]
