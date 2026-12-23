from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.permissions import roles_required
from patients.models import Patient

from .forms import AppointmentForm, ClinicHoursForm, HolidayForm
from .models import Appointment, ClinicHours, Holiday
from .services import get_clinic_day_status


@login_required
def appointment_list_view(request):
    date_str = request.GET.get("date", "").strip()
    show_all = request.GET.get("show") == "all"
    status_filter = request.GET.get("status", "").strip()

    selected_date = timezone.localdate()
    if date_str:
        try:
            selected_date = date.fromisoformat(date_str)
        except ValueError:
            selected_date = timezone.localdate()

    qs = Appointment.objects.select_related("patient", "assigned_to")
    if not show_all:
        qs = qs.filter(appointment_date=selected_date)
    if status_filter in dict(Appointment.Status.choices):
        qs = qs.filter(status=status_filter)

    day_status = get_clinic_day_status(selected_date)

    return render(
        request,
        "appointments/appointment_list.html",
        {
            "page_title": "Appointments & Bookings",
            "appointments": qs,
            "selected_date": selected_date,
            "show_all": show_all,
            "status_filter": status_filter,
            "status_choices": Appointment.Status.choices,
            "day_status": day_status,
        },
    )


@login_required
def appointment_create_view(request):
    initial = {}
    patient_id = request.GET.get("patient")
    if patient_id:
        patient = Patient.objects.filter(pk=patient_id).first()
        if patient:
            initial.update(
                {
                    "patient": patient.pk,
                    "patient_name": patient.full_name,
                    "age": patient.age,
                    "phone": patient.phone,
                    "address": patient.address,
                }
            )
    prefill_date = request.GET.get("date")
    if prefill_date:
        initial["appointment_date"] = prefill_date

    if request.method == "POST":
        form = AppointmentForm(request.POST, is_new=True)
        if form.is_valid():
            appt = form.save(commit=False)
            appt.created_by = request.user
            appt.save()
            messages.success(
                request,
                f"Booked appointment for {appt.patient_name} on {appt.appointment_date:%d %b %Y} at {appt.appointment_time:%H:%M}.",
            )
            return redirect(f"{reverse('appointment_list')}?date={appt.appointment_date.isoformat()}")
    else:
        form = AppointmentForm(initial=initial, is_new=True)

    return render(
        request,
        "appointments/appointment_form.html",
        {"page_title": "Book Appointment", "form": form, "is_new": True},
    )


@login_required
def appointment_edit_view(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    if request.method == "POST":
        form = AppointmentForm(request.POST, instance=appt, is_new=False)
        if form.is_valid():
            appt = form.save()
            messages.success(request, f"Updated appointment for {appt.patient_name}.")
            return redirect(f"{reverse('appointment_list')}?date={appt.appointment_date.isoformat()}")
    else:
        form = AppointmentForm(instance=appt, is_new=False)

    return render(
        request,
        "appointments/appointment_form.html",
        {"page_title": f"Edit Booking — {appt.patient_name}", "form": form, "appointment": appt, "is_new": False},
    )


@login_required
def appointment_status_view(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    if request.method == "POST":
        new_status = request.POST.get("status", "")
        if new_status in dict(Appointment.Status.choices):
            appt.status = new_status
            appt.save(update_fields=["status", "updated_at"])
            messages.success(request, f"{appt.patient_name} marked as {appt.get_status_display()}.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or reverse("appointment_list")
    return redirect(next_url)


@login_required
def appointment_register_patient_view(request, pk):
    """Convert a booking directly into a registered patient and link it."""
    appt = get_object_or_404(Appointment, pk=pk)
    if appt.patient_id:
        return redirect("patient_detail", pk=appt.patient_id)
    patient = Patient.objects.create(
        full_name=appt.patient_name,
        age=appt.age,
        phone=appt.phone,
        address=appt.address,
        registered_by=request.user,
    )
    appt.patient = patient
    appt.status = Appointment.Status.CHECKED_IN
    appt.save(update_fields=["patient", "status", "updated_at"])
    messages.success(
        request,
        f"Registered {patient.full_name} ({patient.uhid}). You can now add ABHA ID or additional details.",
    )
    return redirect("patient_edit", pk=patient.pk)


@login_required
def clinic_hours_api(request):
    date_str = request.GET.get("date", "")
    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return JsonResponse({"error": "Invalid date"}, status=400)
    status = get_clinic_day_status(target)
    return JsonResponse(
        {
            "date": target.isoformat(),
            "day_name": status["day_name"],
            "is_holiday": status["is_holiday"],
            "holiday_name": status["holiday_name"],
            "is_open": status["is_open"],
            "shifts": [
                {
                    "start": s.start_time.strftime("%H:%M"),
                    "end": s.end_time.strftime("%H:%M"),
                    "label": s.shift_label,
                }
                for s in status["shifts"]
            ],
        }
    )


@login_required
def clinic_hours_list_view(request):
    hours = ClinicHours.objects.all().order_by("day_of_week", "start_time")
    grouped = []
    for day_val, day_label in ClinicHours.DayOfWeek.choices:
        day_shifts = [h for h in hours if h.day_of_week == day_val]
        grouped.append({"day_val": day_val, "day_label": day_label, "shifts": day_shifts})

    return render(
        request,
        "appointments/clinic_hours_list.html",
        {
            "page_title": "Active Clinic Hours",
            "grouped_hours": grouped,
            "can_edit": request.user.can_manage_schedule,
        },
    )


@roles_required(User.Role.ADMIN)
def clinic_hours_create_view(request):
    initial = {}
    day = request.GET.get("day")
    if day and day.isdigit():
        initial["day_of_week"] = int(day)
    if request.method == "POST":
        form = ClinicHoursForm(request.POST)
        if form.is_valid():
            ch = form.save()
            messages.success(request, f"Added clinic hours for {ch.get_day_of_week_display()}.")
            return redirect("clinic_hours_list")
    else:
        form = ClinicHoursForm(initial=initial)
    return render(
        request,
        "appointments/clinic_hours_form.html",
        {"page_title": "Add Clinic Hours", "form": form, "is_new": True},
    )


@roles_required(User.Role.ADMIN)
def clinic_hours_edit_view(request, pk):
    ch = get_object_or_404(ClinicHours, pk=pk)
    if request.method == "POST":
        form = ClinicHoursForm(request.POST, instance=ch)
        if form.is_valid():
            ch = form.save()
            messages.success(request, f"Updated clinic hours for {ch.get_day_of_week_display()}.")
            return redirect("clinic_hours_list")
    else:
        form = ClinicHoursForm(instance=ch)
    return render(
        request,
        "appointments/clinic_hours_form.html",
        {"page_title": f"Edit Clinic Hours — {ch.get_day_of_week_display()}", "form": form, "ch": ch, "is_new": False},
    )


@roles_required(User.Role.ADMIN)
def clinic_hours_delete_view(request, pk):
    ch = get_object_or_404(ClinicHours, pk=pk)
    if request.method == "POST":
        day_name = ch.get_day_of_week_display()
        ch.delete()
        messages.success(request, f"Removed shift for {day_name}.")
    return redirect("clinic_hours_list")


@login_required
def holiday_list_view(request):
    holidays = Holiday.objects.all().order_by("date")
    return render(
        request,
        "appointments/holiday_list.html",
        {
            "page_title": "Clinic Holidays",
            "holidays": holidays,
            "can_edit": request.user.can_manage_schedule,
            "today": timezone.localdate(),
        },
    )


@roles_required(User.Role.ADMIN)
def holiday_create_view(request):
    if request.method == "POST":
        form = HolidayForm(request.POST)
        if form.is_valid():
            h = form.save()
            messages.success(request, f"Added holiday: {h.name} ({h.date:%d %b %Y}).")
            return redirect("holiday_list")
    else:
        form = HolidayForm()
    return render(
        request,
        "appointments/holiday_form.html",
        {"page_title": "Add Holiday", "form": form, "is_new": True},
    )


@roles_required(User.Role.ADMIN)
def holiday_edit_view(request, pk):
    holiday = get_object_or_404(Holiday, pk=pk)
    if request.method == "POST":
        form = HolidayForm(request.POST, instance=holiday)
        if form.is_valid():
            h = form.save()
            messages.success(request, f"Updated holiday: {h.name}.")
            return redirect("holiday_list")
    else:
        form = HolidayForm(instance=holiday)
    return render(
        request,
        "appointments/holiday_form.html",
        {"page_title": f"Edit Holiday — {holiday.name}", "form": form, "holiday": holiday, "is_new": False},
    )


@roles_required(User.Role.ADMIN)
def holiday_delete_view(request, pk):
    holiday = get_object_or_404(Holiday, pk=pk)
    if request.method == "POST":
        name = holiday.name
        holiday.delete()
        messages.success(request, f"Deleted holiday: {name}.")
    return redirect("holiday_list")
