import calendar
from datetime import date, time, timedelta

from django.db.models import Q

from .models import Appointment, ClinicHours, ClinicHoursTemplate, ClinicSettings, Holiday


def get_consult_time_minutes() -> int:
    return ClinicSettings.get_solo().consult_time_minutes or 10


def get_max_booking_days() -> int:
    return ClinicSettings.get_solo().max_booking_days or 14


def get_default_template():
    return (
        ClinicHoursTemplate.objects.filter(is_default=True).first()
        or ClinicHoursTemplate.objects.order_by("id").first()
    )


def _time_to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _minutes_to_time(m: int) -> time:
    return time(m // 60, m % 60)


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


def _shifts_queryset(template=None):
    qs = ClinicHours.objects.filter(is_active=True)
    if template is not None:
        return qs.filter(template=template)
    return qs


def get_clinic_day_status(target_date: date, template=None):
    """Return structured status (holiday, open/closed, active shifts) for a given date and optional template."""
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
            "template": template,
        }

    shifts = list(
        _shifts_queryset(template=template)
        .filter(day_of_week=target_date.weekday())
        .order_by("start_time")
    )
    return {
        "date": target_date,
        "day_name": day_name,
        "is_holiday": False,
        "holiday_name": "",
        "holiday": None,
        "is_open": bool(shifts),
        "shifts": shifts,
        "template": template,
    }


def is_time_within_clinic_hours(target_date: date, target_time: time, consult_units: int = 1, template=None):
    """Validate whether [target_time, target_time + consult_units * slot] fits inside an active shift."""
    status = get_clinic_day_status(target_date, template=template)
    t_suffix = f" for template '{template.name}'" if template else ""
    if status["is_holiday"]:
        return False, f"Clinic is closed on {target_date:%d-%b-%Y} for holiday: {status['holiday_name']}."
    if not status["is_open"]:
        return False, f"Clinic is closed on {status['day_name']}s{t_suffix}. Please pick an open day."

    consult_minutes = get_consult_time_minutes()
    start_m = _time_to_minutes(target_time)
    end_m = start_m + max(1, consult_units) * consult_minutes

    for shift in status["shifts"]:
        shift_start = _time_to_minutes(shift.start_time)
        shift_end = _time_to_minutes(shift.end_time)
        if shift_start <= start_m and end_m <= shift_end:
            return True, ""
        if shift_start <= start_m < shift_end and end_m > shift_end:
            return (
                False,
                f"{consult_units} consult unit(s) ({consult_units * consult_minutes} mins) starting at "
                f"{target_time:%H:%M} runs past {shift.end_time:%H:%M}{t_suffix}.",
            )

    ranges = ", ".join(
        f"{s.start_time:%H:%M}–{s.end_time:%H:%M}" + (f" ({s.shift_label})" if s.shift_label else "")
        for s in status["shifts"]
    )
    return (
        False,
        f"Selected time {target_time:%H:%M} is outside active hours on {status['day_name']}{t_suffix} ({ranges}).",
    )


def get_slots_for_date(
    target_date: date,
    day_appointments=None,
    consult_minutes=None,
    all_shifts=None,
    holidays=None,
    template=None,
):
    """Generate ordered consult-time slots for a day with any booked appointments mapped onto them."""
    if consult_minutes is None:
        consult_minutes = get_consult_time_minutes()

    holiday = None
    if holidays is not None:
        for h in holidays:
            if h.date == target_date or (
                h.recurring_yearly and h.date.month == target_date.month and h.date.day == target_date.day
            ):
                holiday = h
                break
    else:
        holiday = get_holiday_for_date(target_date)

    if holiday:
        return {
            "date": target_date,
            "is_holiday": True,
            "holiday_name": holiday.name,
            "is_open": False,
            "slots": [],
            "extra_bookings": [],
            "booked_count": 0,
            "total_slots": 0,
            "is_full": False,
        }

    if all_shifts is not None:
        shifts = [s for s in all_shifts if s.day_of_week == target_date.weekday() and s.is_active]
    else:
        shifts = list(
            _shifts_queryset(template=template)
            .filter(day_of_week=target_date.weekday())
            .order_by("start_time")
        )

    if not shifts:
        return {
            "date": target_date,
            "is_holiday": False,
            "holiday_name": "",
            "is_open": False,
            "slots": [],
            "extra_bookings": [],
            "booked_count": 0,
            "total_slots": 0,
            "is_full": False,
        }

    if day_appointments is None:
        appt_qs = Appointment.objects.filter(appointment_date=target_date).exclude(
            status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
        )
        if template is not None:
            if template.doctor_id:
                appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(assigned_to_id=template.doctor_id))
            else:
                appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(schedule_template__isnull=True))
        day_appointments = list(appt_qs.order_by("appointment_time"))
    else:
        day_appointments = [
            a
            for a in day_appointments
            if a.status not in (Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW)
        ]

    slots = []
    used_appt_ids = set()
    for shift in shifts:
        cur = _time_to_minutes(shift.start_time)
        end = _time_to_minutes(shift.end_time)
        while cur + consult_minutes <= end:
            slot_time = _minutes_to_time(cur)
            slot_end = cur + consult_minutes
            matched = None
            is_cont = False
            for appt in day_appointments:
                a_start = _time_to_minutes(appt.appointment_time)
                a_end = a_start + max(1, appt.consult_units) * consult_minutes
                if a_start <= cur < a_end:
                    matched = appt
                    is_cont = cur > a_start
                    used_appt_ids.add(appt.pk)
                    break
            slots.append(
                {
                    "time_str": slot_time.strftime("%H:%M"),
                    "appointment": matched,
                    "is_continuation": is_cont,
                    "shift_label": shift.shift_label,
                }
            )
            cur = slot_end

    extra_bookings = [a for a in day_appointments if a.pk not in used_appt_ids]

    total_slots = len(slots)
    booked_count = sum(1 for s in slots if s["appointment"] is not None)
    is_full = total_slots > 0 and booked_count >= total_slots

    return {
        "date": target_date,
        "is_holiday": False,
        "holiday_name": "",
        "is_open": True,
        "slots": slots,
        "extra_bookings": extra_bookings,
        "booked_count": booked_count,
        "total_slots": total_slots,
        "is_full": is_full,
    }


def build_month_calendar(year: int, month: int, today: date, template=None):
    """Build a Sunday-starting monthly calendar matrix with per-slot bookings for a template."""
    consult_minutes = get_consult_time_minutes()
    cal = calendar.Calendar(firstweekday=calendar.SUNDAY)
    weeks_dates = cal.monthdatescalendar(year, month)

    first_day = weeks_dates[0][0]
    last_day = weeks_dates[-1][-1]

    all_shifts = list(_shifts_queryset(template=template).order_by("day_of_week", "start_time"))
    holidays = list(Holiday.objects.all())

    appt_qs = Appointment.objects.filter(appointment_date__range=(first_day, last_day)).exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    )
    if template is not None:
        if template.doctor_id:
            appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(assigned_to_id=template.doctor_id))
        else:
            appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(schedule_template__isnull=True))

    by_date = {}
    for a in appt_qs.order_by("appointment_date", "appointment_time"):
        by_date.setdefault(a.appointment_date, []).append(a)

    weeks = []
    for week in weeks_dates:
        row = []
        for d in week:
            info = get_slots_for_date(
                d,
                day_appointments=by_date.get(d, []),
                consult_minutes=consult_minutes,
                all_shifts=all_shifts,
                holidays=holidays,
                template=template,
            )
            info["in_month"] = d.month == month
            info["is_today"] = d == today
            info["iso"] = d.isoformat()
            row.append(info)
        weeks.append(row)

    prev_month_last = date(year, month, 1) - timedelta(days=1)
    next_month_first = date(year, month, calendar.monthrange(year, month)[1]) + timedelta(days=1)

    return {
        "year": year,
        "month": month,
        "month_label": date(year, month, 1).strftime("%B %Y"),
        "prev_year": prev_month_last.year,
        "prev_month": prev_month_last.month,
        "next_year": next_month_first.year,
        "next_month": next_month_first.month,
        "weeks": weeks,
        "day_headers": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        "consult_minutes": consult_minutes,
        "template": template,
    }


def build_booking_calendar(today: date, template=None, max_days=None):
    """Build a Sunday-starting calendar showing ONLY max_days from today (inclusive)."""
    cfg = ClinicSettings.get_solo()
    consult_minutes = cfg.consult_time_minutes or 10
    if max_days is None:
        max_days = cfg.max_booking_days or 14

    start_date = today
    end_date = today + timedelta(days=max_days - 1)

    # Align grid start to Sunday and end to Saturday
    days_since_sunday = (start_date.weekday() + 1) % 7
    grid_start = start_date - timedelta(days=days_since_sunday)
    days_until_saturday = 6 - ((end_date.weekday() + 1) % 7)
    grid_end = end_date + timedelta(days=days_until_saturday)

    all_shifts = list(_shifts_queryset(template=template).order_by("day_of_week", "start_time"))
    holidays = list(Holiday.objects.all())

    appt_qs = Appointment.objects.filter(appointment_date__range=(start_date, end_date)).exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
    )
    if template is not None:
        if template.doctor_id:
            appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(assigned_to_id=template.doctor_id))
        else:
            appt_qs = appt_qs.filter(Q(schedule_template=template) | Q(schedule_template__isnull=True))

    by_date = {}
    for a in appt_qs.order_by("appointment_date", "appointment_time"):
        by_date.setdefault(a.appointment_date, []).append(a)

    weeks = []
    cur = grid_start
    while cur <= grid_end:
        row = []
        for _ in range(7):
            in_window = start_date <= cur <= end_date
            if in_window:
                info = get_slots_for_date(
                    cur,
                    day_appointments=by_date.get(cur, []),
                    consult_minutes=consult_minutes,
                    all_shifts=all_shifts,
                    holidays=holidays,
                    template=template,
                )
            else:
                info = {
                    "date": cur,
                    "is_holiday": False,
                    "holiday_name": "",
                    "is_open": False,
                    "slots": [],
                    "extra_bookings": [],
                    "booked_count": 0,
                    "total_slots": 0,
                    "is_full": False,
                }
            info["in_window"] = in_window
            info["in_month"] = in_window
            info["is_today"] = cur == today
            info["iso"] = cur.isoformat()
            row.append(info)
            cur += timedelta(days=1)
        weeks.append(row)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "max_days": max_days,
        "range_label": f"{start_date:%d-%b-%Y} – {end_date:%d-%b-%Y}",
        "weeks": weeks,
        "day_headers": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        "consult_minutes": consult_minutes,
        "template": template,
    }
