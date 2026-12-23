import csv
import io
import os
import zipfile

from django.core import serializers
from django.utils import timezone

from accounts.models import User
from billing.models import Invoice
from clinical.models import Visit
from patients.models import Patient, PatientDocument

from .models import (
    Appointment,
    ClinicHours,
    ClinicHoursTemplate,
    ClinicSettings,
    ExportLog,
    ExportSettings,
    Holiday,
)


def make_export_filename(now_local=None) -> str:
    """Format strictly per specification: dd_mm_yyyy_mm_hh.zip"""
    if now_local is None:
        now_local = timezone.localtime()
    return f"{now_local.strftime('%d_%m_%Y_%M_%H')}.zip"


def _csv_bytes(headers, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


def build_export_zip_bytes() -> bytes:
    """Build an in-memory ZIP containing CSV tables for Excel/Access and full JSON snapshot."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. Patients
        zf.writestr(
            "patients.csv",
            _csv_bytes(
                [
                    "UHID",
                    "Full Name",
                    "Age",
                    "DOB",
                    "Gender",
                    "Phone",
                    "Address",
                    "ABHA ID",
                    "ABHA Address",
                    "ABHA Verified",
                    "Blood Group",
                    "Allergies",
                    "Emergency Contact Name",
                    "Emergency Contact Number",
                    "Registered At",
                ],
                [
                    [
                        p.uhid,
                        p.full_name,
                        p.age,
                        p.date_of_birth.strftime("%d-%b-%Y") if p.date_of_birth else "",
                        p.get_gender_display(),
                        p.phone,
                        p.address,
                        p.abha_id or "",
                        p.abha_address,
                        "Yes" if p.abha_verified else "No",
                        p.blood_group,
                        p.allergies,
                        p.emergency_contact,
                        p.emergency_contact_phone,
                        timezone.localtime(p.created_at).strftime("%d-%b-%Y %H:%M"),
                    ]
                    for p in Patient.objects.all().order_by("id")
                ],
            ),
        )

        # 2. Appointments / Bookings
        zf.writestr(
            "appointments.csv",
            _csv_bytes(
                [
                    "ID",
                    "Patient UHID",
                    "Name",
                    "Age",
                    "Phone",
                    "Address",
                    "Pincode",
                    "Template",
                    "Appointment Date",
                    "Booked Time",
                    "Consult Units",
                    "Doctor",
                    "Reason",
                    "Status",
                ],
                [
                    [
                        a.pk,
                        a.patient.uhid if a.patient_id else "",
                        a.patient_name,
                        a.age,
                        a.phone,
                        a.address,
                        a.pincode,
                        a.schedule_template.name if a.schedule_template_id else "",
                        a.appointment_date.strftime("%d-%b-%Y"),
                        a.appointment_time.strftime("%H:%M"),
                        a.consult_units,
                        a.assigned_to.display_name if a.assigned_to_id else "",
                        a.reason,
                        a.get_status_display(),
                    ]
                    for a in Appointment.objects.select_related("patient", "schedule_template", "assigned_to").order_by("id")
                ],
            ),
        )

        # 3. Clinical Visits
        zf.writestr(
            "clinical_visits.csv",
            _csv_bytes(
                [
                    "Visit ID",
                    "Patient UHID",
                    "Patient Name",
                    "Date of Consultation",
                    "Doctor",
                    "History",
                    "Clinical Details",
                    "BP (mmHg)",
                    "Pulse (bpm)",
                    "Temp (F)",
                    "SpO2 (%)",
                    "Weight (kg)",
                    "Height (cm)",
                    "Examination Findings",
                    "Investigation Ordered",
                    "Impression",
                    "Plan/Discussion",
                    "Advice",
                    "Follow-up Plan",
                    "Follow-up Date",
                ],
                [
                    [
                        v.pk,
                        v.patient.uhid,
                        v.patient.full_name,
                        v.consult_date.strftime("%d-%b-%Y")
                        if v.consult_date
                        else timezone.localtime(v.visit_date).strftime("%d-%b-%Y"),
                        v.attending_doctor.display_name if v.attending_doctor_id else "",
                        v.history,
                        v.chief_complaints,
                        v.blood_pressure,
                        v.pulse_bpm or "",
                        v.temperature_f or "",
                        v.spo2_percent or "",
                        v.weight_kg or "",
                        v.height_cm or "",
                        v.examination_notes,
                        v.investigation_ordered,
                        v.impression,
                        v.plan,
                        v.advice,
                        v.follow_up_plan,
                        v.follow_up_date.strftime("%d-%b-%Y") if v.follow_up_date else "",
                    ]
                    for v in Visit.objects.select_related("patient", "attending_doctor").order_by("id")
                ],
            ),
        )

        # 4. Billing Invoices
        zf.writestr(
            "invoices.csv",
            _csv_bytes(
                [
                    "Invoice #",
                    "Patient UHID",
                    "Patient Name",
                    "Consultation Fee",
                    "Investigation Fee",
                    "Other Charges",
                    "Discount",
                    "Total Amount",
                    "Payment Status",
                    "Payment Mode",
                    "Notes",
                    "Created At",
                ],
                [
                    [
                        inv.invoice_number,
                        inv.patient.uhid,
                        inv.patient.full_name,
                        inv.consultation_fee,
                        inv.investigation_fee,
                        inv.other_charges,
                        inv.discount,
                        inv.total_amount,
                        inv.get_payment_status_display(),
                        inv.get_payment_mode_display(),
                        inv.notes,
                        timezone.localtime(inv.created_at).strftime("%d-%b-%Y %H:%M"),
                    ]
                    for inv in Invoice.objects.select_related("patient").order_by("id")
                ],
            ),
        )

        # 5. Documents / Scans index
        zf.writestr(
            "documents_index.csv",
            _csv_bytes(
                ["ID", "Patient UHID", "Patient Name", "Category", "Title", "File Path", "Notes", "Uploaded At"],
                [
                    [
                        d.pk,
                        d.patient.uhid,
                        d.patient.full_name,
                        d.get_category_display(),
                        d.title,
                        d.file.name,
                        d.notes,
                        timezone.localtime(d.uploaded_at).strftime("%d-%b-%Y %H:%M"),
                    ]
                    for d in PatientDocument.objects.select_related("patient").order_by("id")
                ],
            ),
        )

        # 6. Staff (no password hashes in CSV)
        zf.writestr(
            "staff.csv",
            _csv_bytes(
                ["Username", "Name", "Role", "Phone", "Qualification", "MC Number", "Designation", "Active"],
                [
                    [
                        u.username,
                        u.get_full_name(),
                        u.get_role_display(),
                        u.phone,
                        u.qualification,
                        u.registration_number,
                        u.designation,
                        "Yes" if u.is_active else "No",
                    ]
                    for u in User.objects.all().order_by("id")
                ],
            ),
        )

        # 7. Clinic Hours, Templates & Holidays
        zf.writestr(
            "clinic_hours.csv",
            _csv_bytes(
                ["Template", "Day", "Label", "From", "To", "Open"],
                [
                    [
                        ch.template.name if ch.template_id else "",
                        ch.get_day_of_week_display(),
                        ch.shift_label,
                        ch.start_time.strftime("%H:%M"),
                        ch.end_time.strftime("%H:%M"),
                        "Yes" if ch.is_active else "No",
                    ]
                    for ch in ClinicHours.objects.select_related("template").order_by("template_id", "day_of_week", "start_time")
                ],
            ),
        )
        zf.writestr(
            "holidays.csv",
            _csv_bytes(
                ["Date", "Holiday", "Recurring Yearly", "Notes"],
                [
                    [h.date.strftime("%d-%b-%Y"), h.name, "Yes" if h.recurring_yearly else "No", h.notes]
                    for h in Holiday.objects.all().order_by("date")
                ],
            ),
        )

        # 8. Full JSON fixture of clinic data (for restore / migration)
        all_objects = (
            list(ClinicSettings.objects.all())
            + list(ClinicHoursTemplate.objects.all())
            + list(ClinicHours.objects.all())
            + list(Holiday.objects.all())
            + list(Patient.objects.all())
            + list(Appointment.objects.all())
            + list(Visit.objects.all())
            + list(PatientDocument.objects.all())
            + list(Invoice.objects.all())
        )
        zf.writestr("clinic_backup.json", serializers.serialize("json", all_objects, indent=2))

    return buf.getvalue()


def _write_to_folder(folder_path: str, filename: str, data: bytes):
    path = (folder_path or "").strip()
    if not path:
        return True, "Not configured"
    try:
        os.makedirs(path, exist_ok=True)
        full_path = os.path.join(path, filename)
        with open(full_path, "wb") as fh:
            fh.write(data)
        return True, f"Saved: {full_path}"
    except OSError as exc:
        return False, f"Error: {exc}"


def run_export(trigger: str = ExportLog.Trigger.MANUAL, user=None):
    """Create the export archive and save to both configured destination folders."""
    cfg = ExportSettings.get_solo()
    now_local = timezone.localtime()
    filename = make_export_filename(now_local)
    data = build_export_zip_bytes()

    ok1, msg1 = _write_to_folder(cfg.destination_folder_1, filename, data)
    ok2, msg2 = _write_to_folder(cfg.destination_folder_2, filename, data)
    overall_ok = ok1 and ok2

    log = ExportLog.objects.create(
        trigger=trigger,
        filename=filename,
        destination_1_status=msg1,
        destination_2_status=msg2,
        success=overall_ok,
        triggered_by=user,
    )

    if trigger == ExportLog.Trigger.AUTO:
        cfg.last_auto_export_at = timezone.now()
        cfg.save(update_fields=["last_auto_export_at", "updated_at"])

    return log, data, filename


def is_auto_export_due(cfg: ExportSettings, now_local=None) -> bool:
    """Return True if automatic export is enabled, scheduled time has passed, and hasn't run this period."""
    if not cfg.auto_export_enabled:
        return False
    if not (cfg.destination_folder_1.strip() or cfg.destination_folder_2.strip()):
        return False

    if now_local is None:
        now_local = timezone.localtime()

    # Check whether scheduled time of day has been reached
    if now_local.time() < cfg.export_time:
        return False

    last_local = timezone.localtime(cfg.last_auto_export_at) if cfg.last_auto_export_at else None

    if cfg.frequency == ExportSettings.Frequency.DAILY:
        return last_local is None or last_local.date() < now_local.date()

    if cfg.frequency == ExportSettings.Frequency.WEEKLY:
        if now_local.weekday() != cfg.weekly_day:
            return False
        return last_local is None or last_local.date() < now_local.date()

    if cfg.frequency == ExportSettings.Frequency.MONTHLY:
        if now_local.day != cfg.monthly_day:
            return False
        return last_local is None or (last_local.year, last_local.month) != (now_local.year, now_local.month)

    return False
