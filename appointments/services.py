from datetime import date, time

from django.db.models import Q

from .models import ClinicHours, Holiday


def get_holiday_for_date(target_date: date):
    """Return matching Holiday for exact date or recurring yearly month/day."""
    exact = Holiday.objects.filter(date=target_date).first()
    if exact:
        return exact
    return Holiday.objects.filter(
        recurring_yearly=True,
        date__month=target_date.month,
        date__day=target_date.day,
    ).first()


def get_clinic_day_status(target_date: date):
    """Return structured status (holiday, open/closed, active shifts) for a given date."""
    day_name = target_date.strftime("%A")
    holiday = get_holiday_for_date(target_date)
    if holiday:
        return {
            "date": target_date,
            "day_name": day_name,
            "is_holiday": True,
            "holiday_name": holiday.name,
            "holiday": holiday,
            "is_open": False,
            "shifts": [],
        }

    shifts = list(
        ClinicHours.objects.filter(
            day_of_week=target_date.weekday(),
            is_active=True,
        ).order_by("start_time")
    )
    return {
        "date": target_date,
        "day_name": day_name,
        "is_holiday": False,
        "holiday_name": "",
        "holiday": None,
        "is_open": bool(shifts),
        "shifts": shifts,
    }


def is_time_within_clinic_hours(target_date: date, target_time: time):
    """Validate whether (date, time) falls inside active clinic hours and not on a holiday.

    Returns (ok: bool, error_message: str).
    """
    status = get_clinic_day_status(target_date)
    if status["is_holiday"]:
        return False, f"Clinic is closed on {target_date:%d %b %Y} for holiday: {status['holiday_name']}."
    if not status["is_open"]:
        return False, f"Clinic is closed on {status['day_name']}s. Please pick an open day."

    for shift in status["shifts"]:
        if shift.start_time <= target_time <= shift.end_time:
            return True, ""

    ranges = ", ".join(
        f"{s.start_time:%H:%M}–{s.end_time:%H:%M}" + (f" ({s.shift_label})" if s.shift_label else "")
        for s in status["shifts"]
    )
    return (
        False,
        f"Selected time {target_time:%H:%M} is outside active clinic hours on {status['day_name']} ({ranges}).",
    )
