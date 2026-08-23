from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from routers.daily_logs import AttendanceInput, calc_status, summary


@pytest.mark.parametrize(
    ("morning", "evening", "expected"),
    [
        (False, False, "incomplete"),
        (True, False, "morning_only"),
        (False, True, "evening_only"),
        (True, True, "complete"),
    ],
)
def test_log_status_from_submitted_shifts(morning, evening, expected):
    log = SimpleNamespace(morning_submitted=morning, evening_submitted=evening)
    assert calc_status(log) == expected


def test_shift_summary_counts_na_and_attendance_statuses():
    rows = [
        SimpleNamespace(morning_status="present"),
        SimpleNamespace(morning_status="absent"),
        SimpleNamespace(morning_status="late"),
        SimpleNamespace(morning_status="na"),
    ]
    assert summary(rows, "morning") == {
        "present": 1, "absent": 1, "late": 1, "left_early": 0, "na": 1, "total": 4,
    }


def test_both_shift_assignment_accepts_both_statuses():
    attendance = AttendanceInput(
        employee_id="45196d83-b66e-43f5-96a6-964f0ad9fb5f",
        shift_assignment="both",
        morning_status="present",
        evening_status="late",
    )
    assert attendance.morning_status == "present"
    assert attendance.evening_status == "late"


def test_invalid_shift_assignment_is_rejected():
    with pytest.raises(ValidationError):
        AttendanceInput(
            employee_id="45196d83-b66e-43f5-96a6-964f0ad9fb5f",
            shift_assignment="night",
        )
