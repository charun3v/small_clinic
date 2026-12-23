from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.permissions import roles_required
from patients.models import Patient

from .export_service import build_export_zip_bytes, make_export_filename, run_export
from .forms import (
    AppointmentForm,
    ClinicHoursForm,
    ClinicHoursTemplateForm,
    ClinicSettingsForm,
    DataImportForm,
    ExportSettingsForm,
    HolidayForm,
    QuickApplyShiftForm,
)
from .import_service import build_csv_template_bytes, import_uploaded_file
from .models import (
    Appointment,
    ClinicHours,
    ClinicHoursTemplate,
    ClinicSettings,
    ExportLog,
    ExportSettings,
    Holiday,
)
from .services import (
    build_booking_calendar,
    get_clinic_day_status,
    get_consult_time_minutes,
    get_default_template,
    get_max_booking_days,
)


def _get_requested_year_month(request, fallback_date):
    try:
        year = int(request.GET.get("year", fallback_date.year))
        month = int(request.GET.get("month", fallback_date.month))
        if not (1 <= month <= 12) or not (1900 <= year <= 2100):
            raise ValueError
    except (ValueError, TypeError):
        year, month = fallback_date.year, fallback_date.month
    return year, month


def _resolve_template(request):
    """Return selected ClinicHoursTemplate from ?template= param, or None if 'all', else default."""
    t_param = request.GET.get("template", "").strip()
    if t_param == "all":
        return None
    if t_param.isdigit():
        t = ClinicHoursTemplate.objects.select_related("doctor").filter(pk=int(t_param)).first()
        if t:
            return t
    return get_default_template()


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

    qs = Appointment.objects.select_related("patient", "assigned_to", "schedule_template")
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
    today = timezone.localdate()
    templates = ClinicHoursTemplate.objects.select_related("doctor").all()
    selected_template = _resolve_template(request)

    initial = {}
    if selected_template:
        initial["schedule_template"] = selected_template.pk
        if selected_template.doctor_id:
            initial["assigned_to"] = selected_template.doctor_id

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
    fallback_date = today
    if prefill_date:
        initial["appointment_date"] = prefill_date
        try:
            fallback_date = date.fromisoformat(prefill_date)
        except ValueError:
            pass
    prefill_time = request.GET.get("time")
    if prefill_time:
        initial["appointment_time"] = prefill_time

    year, month = _get_requested_year_month(request, fallback_date)

    if request.method == "POST":
        form = AppointmentForm(request.POST, is_new=True)
        if form.is_valid():
            appt = form.save(commit=False)
            appt.created_by = request.user
            appt.save()
            messages.success(
                request,
                f"Booked {appt.patient_name} on {appt.appointment_date:%d-%b-%Y} at {appt.appointment_time:%H:%M} "
                f"({appt.consult_units} consult unit{'s' if appt.consult_units != 1 else ''}).",
            )
            t_qs = f"&template={appt.schedule_template_id}" if appt.schedule_template_id else ""
            return redirect(
                f"{reverse('appointment_create')}?year={appt.appointment_date.year}&month={appt.appointment_date.month}{t_qs}"
            )
        submitted_date = request.POST.get("appointment_date")
        if submitted_date:
            try:
                sd = date.fromisoformat(submitted_date)
                year, month = sd.year, sd.month
            except ValueError:
                pass
        submitted_tid = request.POST.get("schedule_template")
        if submitted_tid and submitted_tid.isdigit():
            st = ClinicHoursTemplate.objects.filter(pk=int(submitted_tid)).first()
            if st:
                selected_template = st
    else:
        form = AppointmentForm(initial=initial, is_new=True)

    cal_data = build_booking_calendar(today, template=selected_template)

    return render(
        request,
        "appointments/appointment_form.html",
        {
            "page_title": "Book Appointment",
            "form": form,
            "is_new": True,
            "calendar": cal_data,
            "consult_minutes": cal_data["consult_minutes"],
            "max_booking_days": cal_data["max_days"],
            "templates": templates,
            "selected_template": selected_template,
        },
    )


@login_required
def appointment_edit_view(request, pk):
    today = timezone.localdate()
    appt = get_object_or_404(Appointment, pk=pk)
    templates = ClinicHoursTemplate.objects.select_related("doctor").all()

    if request.GET.get("template"):
        selected_template = _resolve_template(request)
    else:
        selected_template = appt.schedule_template or get_default_template()

    year, month = _get_requested_year_month(request, appt.appointment_date)

    if request.method == "POST":
        form = AppointmentForm(request.POST, instance=appt, is_new=False)
        if form.is_valid():
            appt = form.save()
            messages.success(request, f"Updated booking for {appt.patient_name}.")
            t_qs = f"&template={appt.schedule_template_id}" if appt.schedule_template_id else ""
            return redirect(
                f"{reverse('appointment_create')}?year={appt.appointment_date.year}&month={appt.appointment_date.month}{t_qs}"
            )
    else:
        form = AppointmentForm(instance=appt, is_new=False)

    cal_data = build_booking_calendar(today, template=selected_template)

    return render(
        request,
        "appointments/appointment_form.html",
        {
            "page_title": f"Edit Booking — {appt.patient_name}",
            "form": form,
            "appointment": appt,
            "is_new": False,
            "calendar": cal_data,
            "consult_minutes": cal_data["consult_minutes"],
            "max_booking_days": cal_data["max_days"],
            "templates": templates,
            "selected_template": selected_template,
        },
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
    template = None
    tid = request.GET.get("template", "").strip()
    if tid.isdigit():
        template = ClinicHoursTemplate.objects.filter(pk=int(tid)).first()
    status = get_clinic_day_status(target, template=template)
    return JsonResponse(
        {
            "date": target.isoformat(),
            "day_name": status["day_name"],
            "is_holiday": status["is_holiday"],
            "holiday_name": status["holiday_name"],
            "is_open": status["is_open"],
            "consult_minutes": get_consult_time_minutes(),
            "max_booking_days": get_max_booking_days(),
            "template_name": template.name if template else "",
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


@roles_required(User.Role.ADMIN)
def clinic_settings_view(request):
    cfg = ClinicSettings.get_solo()
    if request.method == "POST":
        form = ClinicSettingsForm(request.POST, instance=cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Clinic & booking settings updated.")
            return redirect("clinic_settings")
    else:
        form = ClinicSettingsForm(instance=cfg)
    return render(
        request,
        "appointments/clinic_settings.html",
        {"page_title": "Clinic & Booking Settings", "form": form, "cfg": cfg},
    )


@login_required
def clinic_hours_list_view(request):
    templates = list(ClinicHoursTemplate.objects.select_related("doctor").prefetch_related("shifts").all())
    selected_template = _resolve_template(request)

    if selected_template:
        hours = selected_template.shifts.all().order_by("day_of_week", "start_time")
    else:
        hours = ClinicHours.objects.all().order_by("day_of_week", "start_time")

    grouped = []
    for day_val, day_label in ClinicHours.DayOfWeek.choices:
        day_shifts = [h for h in hours if h.day_of_week == day_val]
        grouped.append({"day_val": day_val, "day_label": day_label, "shifts": day_shifts})

    quick_form = QuickApplyShiftForm()

    return render(
        request,
        "appointments/clinic_hours_list.html",
        {
            "page_title": "Active Clinic Hours & Templates",
            "templates": templates,
            "selected_template": selected_template,
            "grouped_hours": grouped,
            "quick_form": quick_form,
            "can_edit": request.user.can_manage_schedule,
            "consult_minutes": get_consult_time_minutes(),
            "max_booking_days": get_max_booking_days(),
        },
    )


@roles_required(User.Role.ADMIN)
def template_create_view(request):
    if request.method == "POST":
        form = ClinicHoursTemplateForm(request.POST)
        if form.is_valid():
            tpl = form.save()
            messages.success(
                request,
                f"Created working hour template '{tpl.name}'. Now add working hours below.",
            )
            return redirect(f"{reverse('clinic_hours_list')}?template={tpl.pk}")
    else:
        form = ClinicHoursTemplateForm()
    return render(
        request,
        "appointments/template_form.html",
        {"page_title": "New Working Hour Template", "form": form, "is_new": True},
    )


@roles_required(User.Role.ADMIN)
def template_edit_view(request, pk):
    tpl = get_object_or_404(ClinicHoursTemplate, pk=pk)
    if request.method == "POST":
        form = ClinicHoursTemplateForm(request.POST, instance=tpl)
        if form.is_valid():
            tpl = form.save()
            messages.success(request, f"Updated template '{tpl.name}'.")
            return redirect(f"{reverse('clinic_hours_list')}?template={tpl.pk}")
    else:
        form = ClinicHoursTemplateForm(instance=tpl)
    return render(
        request,
        "appointments/template_form.html",
        {"page_title": f"Edit Template — {tpl.name}", "form": form, "template_obj": tpl, "is_new": False},
    )


@roles_required(User.Role.ADMIN)
def template_delete_view(request, pk):
    tpl = get_object_or_404(ClinicHoursTemplate, pk=pk)
    if request.method == "POST":
        name = tpl.name
        tpl.delete()
        messages.success(request, f"Deleted template '{name}'.")
    return redirect("clinic_hours_list")


@roles_required(User.Role.ADMIN)
def template_quick_apply_view(request, pk):
    """Apply a From–To shift to multiple days on a template in one submit."""
    tpl = get_object_or_404(ClinicHoursTemplate, pk=pk)
    if request.method == "POST":
        form = QuickApplyShiftForm(request.POST)
        if form.is_valid():
            count = 0
            for day_str in form.cleaned_data["days"]:
                ClinicHours.objects.create(
                    template=tpl,
                    day_of_week=int(day_str),
                    shift_label=form.cleaned_data["shift_label"],
                    start_time=form.cleaned_data["start_time"],
                    end_time=form.cleaned_data["end_time"],
                    is_active=form.cleaned_data["is_active"],
                )
                count += 1
            messages.success(
                request,
                f"Added {form.cleaned_data['start_time']:%H:%M}–{form.cleaned_data['end_time']:%H:%M} "
                f"to {count} day(s) in '{tpl.name}'.",
            )
        else:
            messages.error(request, "Please select at least one day and ensure 'To' time is later than 'From' time.")
    return redirect(f"{reverse('clinic_hours_list')}?template={tpl.pk}")


@roles_required(User.Role.ADMIN)
def clinic_hours_create_view(request):
    initial = {}
    day = request.GET.get("day")
    if day and day.isdigit():
        initial["day_of_week"] = int(day)
    tid = request.GET.get("template")
    if tid and tid.isdigit():
        initial["template"] = int(tid)
    if request.method == "POST":
        form = ClinicHoursForm(request.POST)
        if form.is_valid():
            ch = form.save()
            messages.success(request, f"Added clinic hours for {ch.get_day_of_week_display()}.")
            t_qs = f"?template={ch.template_id}" if ch.template_id else ""
            return redirect(f"{reverse('clinic_hours_list')}{t_qs}")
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
            t_qs = f"?template={ch.template_id}" if ch.template_id else ""
            return redirect(f"{reverse('clinic_hours_list')}{t_qs}")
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
    tid = ch.template_id
    if request.method == "POST":
        day_name = ch.get_day_of_week_display()
        ch.delete()
        messages.success(request, f"Removed shift for {day_name}.")
    t_qs = f"?template={tid}" if tid else ""
    return redirect(f"{reverse('clinic_hours_list')}{t_qs}")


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
            messages.success(request, f"Added holiday: {h.name} ({h.date:%d-%b-%Y}).")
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


@roles_required(User.Role.ADMIN)
def export_settings_view(request):
    cfg = ExportSettings.get_solo()
    if request.method == "POST":
        form = ExportSettingsForm(request.POST, instance=cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Data Transfer export settings saved.")
            return redirect("export_settings")
    else:
        form = ExportSettingsForm(instance=cfg)
    logs = ExportLog.objects.select_related("triggered_by")[:20]
    return render(
        request,
        "appointments/export_settings.html",
        {
            "page_title": "Data Transfer",
            "form": form,
            "import_form": DataImportForm(),
            "cfg": cfg,
            "logs": logs,
            "sample_filename": make_export_filename(),
        },
    )


@roles_required(User.Role.ADMIN)
def data_import_view(request):
    if request.method == "POST":
        form = DataImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                summary = import_uploaded_file(
                    form.cleaned_data["file"],
                    target_choice=form.cleaned_data["target"],
                )
                messages.success(
                    request,
                    f"Import complete — Added: {summary['created']}, "
                    f"Duplicates skipped: {summary['duplicates']}, "
                    f"Other skipped: {summary['skipped'] - summary['duplicates']}. "
                    + " ".join(summary["details"]),
                )
            except Exception as exc:
                messages.error(request, f"Import failed: {exc}")
        else:
            messages.error(request, "Please select a valid .xlsx, .csv, or .zip file to import.")
    return redirect("export_settings")


@roles_required(User.Role.ADMIN)
def csv_template_download_view(request, target):
    data, filename = build_csv_template_bytes(target)
    if not data:
        messages.error(request, "Unknown CSV template requested.")
        return redirect("export_settings")
    resp = HttpResponse(data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


@roles_required(User.Role.ADMIN)
def export_manual_run_view(request):
    if request.method == "POST":
        cfg = ExportSettings.get_solo()
        if not (cfg.destination_folder_1.strip() or cfg.destination_folder_2.strip()):
            messages.warning(request, "Please configure at least one Destination Folder before exporting.")
            return redirect("export_settings")
        log, _, fname = run_export(trigger=ExportLog.Trigger.MANUAL, user=request.user)
        if log.success:
            messages.success(request, f"Manual export saved as {fname}.")
        else:
            messages.warning(
                request,
                f"Export {fname} finished with an error. Check Export History below for folder details.",
            )
    return redirect("export_settings")


@roles_required(User.Role.ADMIN)
def export_download_view(request):
    data = build_export_zip_bytes()
    filename = make_export_filename()
    ExportLog.objects.create(
        trigger=ExportLog.Trigger.MANUAL,
        filename=filename,
        destination_1_status="Downloaded via browser",
        destination_2_status="—",
        success=True,
        triggered_by=request.user,
    )
    resp = HttpResponse(data, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp
