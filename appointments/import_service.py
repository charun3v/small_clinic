import csv
import io
import os
import zipfile
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from django.core import serializers
from django.db import transaction

from accounts.models import User
from billing.models import Invoice
from clinical.models import Visit
from patients.models import Patient, normalize_abha_id

from .models import Appointment, ClinicHoursTemplate, Holiday

DATE_FORMATS = ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y")
TIME_FORMATS = ("%H:%M", "%H:%M:%S", "%I:%M %p")

CSV_TEMPLATES = {
    "patients": {
        "filename": "patients_template.csv",
        "headers": [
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
        ],
        "sample": [
            "",
            "Rahul Nair",
            "35",
            "15-May-1991",
            "Male",
            "9876543210",
            "12 MG Road",
            "91-1234-5678-9012",
            "rahul.nair@abdm",
            "No",
            "O+",
            "None",
            "Anita Nair",
            "9876501234",
        ],
    },
    "appointments": {
        "filename": "appointments_template.csv",
        "headers": [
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
        "sample": [
            "CLN-0001",
            "Rahul Nair",
            "35",
            "9876543210",
            "12 MG Road",
            "560001",
            "UB Evening",
            "24-Dec-2026",
            "15:30",
            "1",
            "Dr. Vikram Mehta",
            "Follow-up",
            "Booked",
        ],
    },
    "visits": {
        "filename": "clinical_visits_template.csv",
        "headers": [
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
        "sample": [
            "CLN-0001",
            "Rahul Nair",
            "24-Dec-2026",
            "Dr. Ananya Rao",
            "No known comorbidities",
            "Fever for 2 days",
            "120/80",
            "78",
            "99.2",
            "98",
            "72",
            "172",
            "Throat mild congestion",
            "CBC",
            "Acute viral fever",
            "Tab Paracetamol 500mg SOS",
            "Rest and fluids",
            "Review in 3 days",
            "27-Dec-2026",
        ],
    },
    "invoices": {
        "filename": "invoices_template.csv",
        "headers": [
            "Invoice #",
            "Patient UHID",
            "Consultation Fee",
            "Investigation Fee",
            "Other Charges",
            "Discount",
            "Payment Status",
            "Payment Mode",
            "Notes",
        ],
        "sample": [
            "",
            "CLN-0001",
            "500.00",
            "0.00",
            "0.00",
            "0.00",
            "Paid",
            "UPI",
            "OPD Consultation",
        ],
    },
    "holidays": {
        "filename": "holidays_template.csv",
        "headers": ["Date", "Holiday", "Recurring Yearly", "Notes"],
        "sample": ["25-Dec-2026", "Christmas Day", "Yes", "Clinic closed"],
    },
}


def build_csv_template_bytes(target: str):
    spec = CSV_TEMPLATES.get(target)
    if not spec:
        return None, None
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(spec["headers"])
    writer.writerow(spec["sample"])
    return buf.getvalue().encode("utf-8-sig"), spec["filename"]


def _parse_date(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    text = str(val).strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_time(val):
    if val is None:
        return None
    if isinstance(val, time):
        return val
    if isinstance(val, datetime):
        return val.time()
    text = str(val).strip()
    if not text:
        return None
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def _parse_int(val, default=None):
    if val is None or str(val).strip() == "":
        return default
    try:
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return default


def _parse_decimal(val, default=None):
    if val is None or str(val).strip() == "":
        return default
    try:
        return Decimal(str(val).strip())
    except (InvalidOperation, ValueError, TypeError):
        return default


def _parse_bool(val):
    return str(val or "").strip().lower() in ("yes", "true", "1", "y")


def _norm_key(h):
    return str(h or "").strip().lower().replace("_", " ").replace("-", " ")


def _dict_rows(headers, data_rows):
    norm_headers = [_norm_key(h) for h in headers]
    out = []
    for row in data_rows:
        if not row or all(str(c or "").strip() == "" for c in row):
            continue
        item = {}
        for idx, key in enumerate(norm_headers):
            item[key] = row[idx] if idx < len(row) else ""
        out.append(item)
    return out


def _detect_target(filename: str, headers):
    fname = os.path.basename(filename).lower()
    hset = {_norm_key(h) for h in headers}
    if "patient" in fname or "abha id" in hset or (
        "uhid" in hset and "date of consultation" not in hset and "invoice #" not in hset and "booked time" not in hset
    ):
        return "patients"
    if "holiday" in fname or ("holiday" in hset and "date" in hset):
        return "holidays"
    if "appointment" in fname or "booking" in fname or "booked time" in hset:
        return "appointments"
    if "visit" in fname or "clinical" in fname or "date of consultation" in hset or "impression" in hset:
        return "visits"
    if "invoice" in fname or "bill" in fname or "invoice #" in hset:
        return "invoices"
    return None


def _get(row, *keys, default=""):
    for k in keys:
        val = row.get(k)
        if val is not None and str(val).strip() != "":
            return val
    return default


def _import_patients(rows, summary):
    for row in rows:
        name = str(_get(row, "full name", "name")).strip()
        phone = str(_get(row, "phone", "phone number")).strip()
        if not name or not phone:
            summary["skipped"] += 1
            continue
        uhid = str(_get(row, "uhid", "patient id")).strip()
        raw_abha = str(_get(row, "abha id", "abha number")).strip()
        abha_id = None
        if raw_abha:
            try:
                abha_id = normalize_abha_id(raw_abha)
            except Exception:
                abha_id = None

        # Strict duplicate check: UHID, ABHA ID, or (Full Name + Phone)
        is_dup = False
        if uhid and Patient.objects.filter(uhid__iexact=uhid).exists():
            is_dup = True
        elif abha_id and Patient.objects.filter(abha_id=abha_id).exists():
            is_dup = True
        elif Patient.objects.filter(full_name__iexact=name, phone=phone[:20]).exists():
            is_dup = True

        if is_dup:
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue

        gender_raw = str(_get(row, "gender", "sex", default="M")).strip().upper()
        gender = "F" if gender_raw.startswith("F") else ("O" if gender_raw.startswith("O") else "M")

        p = Patient(
            full_name=name,
            age=_parse_int(_get(row, "age"), default=0),
            date_of_birth=_parse_date(_get(row, "dob", "date of birth")),
            gender=gender,
            phone=phone[:20],
            address=str(_get(row, "address")).strip(),
            abha_id=abha_id,
            abha_address=str(_get(row, "abha address")).strip().lower(),
            abha_verified=_parse_bool(_get(row, "abha verified")),
            blood_group=str(_get(row, "blood group")).strip()[:10],
            allergies=str(_get(row, "allergies", "known allergies")).strip(),
            emergency_contact=str(_get(row, "emergency contact name", "emergency contact")).strip()[:100],
            emergency_contact_phone=str(_get(row, "emergency contact number")).strip()[:12],
        )
        if uhid:
            p.uhid = uhid
        p.save()
        summary["created"] += 1


def _import_holidays(rows, summary):
    for row in rows:
        h_date = _parse_date(_get(row, "date"))
        h_name = str(_get(row, "holiday", "holiday / reason", "name")).strip()
        if not h_date or not h_name:
            summary["skipped"] += 1
            continue
        if Holiday.objects.filter(date=h_date).exists():
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue
        Holiday.objects.create(
            date=h_date,
            name=h_name[:120],
            recurring_yearly=_parse_bool(_get(row, "recurring yearly", "repeat")),
            notes=str(_get(row, "notes")).strip(),
        )
        summary["created"] += 1


def _find_doctor(name_text):
    txt = str(name_text or "").strip().lower().replace("dr.", "").strip()
    if not txt:
        return None
    for u in User.objects.filter(role__in=[User.Role.DOCTOR, User.Role.CONSULTANT]):
        full = u.get_full_name().lower()
        if txt == u.username.lower() or (full and txt in full):
            return u
    return None


def _import_appointments(rows, summary):
    status_map = {lbl.lower(): val for val, lbl in Appointment.Status.choices}
    for row in rows:
        name = str(_get(row, "name", "patient name")).strip()
        phone = str(_get(row, "phone", "phone number")).strip()
        appt_date = _parse_date(_get(row, "appointment date", "date"))
        appt_time = _parse_time(_get(row, "booked time", "appointment time", "time"))
        if not name or not phone or not appt_date or not appt_time:
            summary["skipped"] += 1
            continue

        # Strict duplicate check: same patient name, phone, date, and time
        if Appointment.objects.filter(
            patient_name__iexact=name[:150],
            phone=phone[:12],
            appointment_date=appt_date,
            appointment_time=appt_time,
        ).exists():
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue

        uhid = str(_get(row, "patient uhid", "uhid")).strip()
        patient = Patient.objects.filter(uhid=uhid).first() if uhid else None
        tpl_name = str(_get(row, "template", "working hour template")).strip()
        tpl = ClinicHoursTemplate.objects.filter(name__iexact=tpl_name).first() if tpl_name else None
        st_raw = str(_get(row, "status", default="Booked")).strip().lower()
        status = status_map.get(st_raw, Appointment.Status.BOOKED)

        Appointment.objects.create(
            patient=patient,
            patient_name=name[:150],
            age=_parse_int(_get(row, "age"), default=0),
            phone=phone[:12],
            address=str(_get(row, "address")).strip(),
            pincode=str(_get(row, "pincode")).strip()[:8],
            schedule_template=tpl,
            appointment_date=appt_date,
            appointment_time=appt_time,
            consult_units=max(1, _parse_int(_get(row, "consult units", "consult time"), default=1)),
            assigned_to=_find_doctor(_get(row, "doctor")),
            reason=str(_get(row, "reason", "reason for visit")).strip()[:255],
            status=status,
        )
        summary["created"] += 1


def _import_visits(rows, summary):
    for row in rows:
        uhid = str(_get(row, "patient uhid", "uhid")).strip()
        patient = Patient.objects.filter(uhid=uhid).first() if uhid else None
        if not patient:
            p_name = str(_get(row, "patient name", "name")).strip()
            if p_name:
                patient = Patient.objects.filter(full_name__iexact=p_name).first()
        if not patient:
            summary["skipped"] += 1
            continue

        consult_date = _parse_date(_get(row, "date of consultation", "consult date"))
        complaints = str(_get(row, "clinical details", "chief complaints", "complaints")).strip()
        impression = str(_get(row, "impression")).strip()
        plan = str(_get(row, "plan/discussion", "plan")).strip()

        # Strict duplicate check: same patient, consult_date, complaints, impression, and plan
        if Visit.objects.filter(
            patient=patient,
            consult_date=consult_date,
            chief_complaints=complaints,
            impression=impression,
            plan=plan,
        ).exists():
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue

        Visit.objects.create(
            patient=patient,
            consult_date=consult_date,
            attending_doctor=_find_doctor(_get(row, "doctor")),
            history=str(_get(row, "history")).strip(),
            chief_complaints=complaints,
            blood_pressure=str(_get(row, "bp (mmhg)", "bp", "blood pressure")).strip()[:20],
            pulse_bpm=_parse_int(_get(row, "pulse (bpm)", "pulse")),
            temperature_f=_parse_decimal(_get(row, "temp (f)", "temperature", "temp")),
            spo2_percent=_parse_int(_get(row, "spo2 (%)", "spo2")),
            weight_kg=_parse_decimal(_get(row, "weight (kg)", "weight")),
            height_cm=_parse_decimal(_get(row, "height (cm)", "height")),
            examination_notes=str(_get(row, "examination findings", "examination")).strip(),
            investigation_ordered=str(_get(row, "investigation ordered", "investigations")).strip(),
            impression=impression,
            plan=plan,
            advice=str(_get(row, "advice")).strip(),
            follow_up_plan=str(_get(row, "follow up plan", "follow up")).strip(),
            follow_up_date=_parse_date(_get(row, "follow up date")),
        )
        summary["created"] += 1


def _import_invoices(rows, summary):
    status_map = {lbl.lower(): val for val, lbl in Invoice.PaymentStatus.choices}
    mode_map = {lbl.lower(): val for val, lbl in Invoice.PaymentMode.choices}
    for row in rows:
        uhid = str(_get(row, "patient uhid", "uhid")).strip()
        patient = Patient.objects.filter(uhid=uhid).first() if uhid else None
        if not patient:
            summary["skipped"] += 1
            continue

        inv_no = str(_get(row, "invoice #", "invoice number")).strip()
        c_fee = _parse_decimal(_get(row, "consultation fee"), default=Decimal("0.00"))
        i_fee = _parse_decimal(_get(row, "investigation fee"), default=Decimal("0.00"))
        o_fee = _parse_decimal(_get(row, "other charges"), default=Decimal("0.00"))
        disc = _parse_decimal(_get(row, "discount"), default=Decimal("0.00"))
        notes = str(_get(row, "notes")).strip()[:255]

        # Strict duplicate check: matching invoice number or exact same patient/amounts/notes
        if inv_no and Invoice.objects.filter(invoice_number__iexact=inv_no).exists():
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue
        if (
            not inv_no
            and Invoice.objects.filter(
                patient=patient,
                consultation_fee=c_fee,
                investigation_fee=i_fee,
                other_charges=o_fee,
                discount=disc,
                notes=notes,
            ).exists()
        ):
            summary["duplicates"] += 1
            summary["skipped"] += 1
            continue

        st = status_map.get(str(_get(row, "payment status", "status")).strip().lower(), Invoice.PaymentStatus.PAID)
        mode = mode_map.get(str(_get(row, "payment mode", "mode")).strip().lower(), Invoice.PaymentMode.CASH)
        inv = Invoice(
            patient=patient,
            consultation_fee=c_fee,
            investigation_fee=i_fee,
            other_charges=o_fee,
            discount=disc,
            payment_status=st,
            payment_mode=mode,
            notes=notes,
        )
        if inv_no:
            inv.invoice_number = inv_no
        inv.save()
        summary["created"] += 1


IMPORTERS = {
    "patients": _import_patients,
    "holidays": _import_holidays,
    "appointments": _import_appointments,
    "visits": _import_visits,
    "invoices": _import_invoices,
}


def _import_table(target: str, headers, data_rows, summary):
    fn = IMPORTERS.get(target)
    if not fn:
        summary["errors"].append(f"Unsupported or unrecognized target table: {target}")
        return
    rows = _dict_rows(headers, data_rows)
    fn(rows, summary)


def _read_csv_bytes(raw: bytes):
    text = raw.decode("utf-8-sig", errors="replace")
    reader = list(csv.reader(io.StringIO(text)))
    if not reader:
        return [], []
    return reader[0], reader[1:]


def _read_xlsx_bytes(raw: bytes):
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not all_rows:
        return [], []
    return list(all_rows[0]), [list(r) for r in all_rows[1:]]


@transaction.atomic
def import_uploaded_file(uploaded_file, target_choice: str = "auto"):
    """Import a CSV, Excel (.xlsx), or ZIP backup file without allowing duplicates."""
    summary = {"created": 0, "duplicates": 0, "skipped": 0, "errors": [], "details": []}
    name = uploaded_file.name
    ext = os.path.splitext(name)[1].lower()
    raw = uploaded_file.read()

    if ext == ".csv":
        headers, rows = _read_csv_bytes(raw)
        target = _detect_target(name, headers) if target_choice == "auto" else target_choice
        if not target:
            raise ValueError("Could not detect data type from CSV. Please select a Data Type.")
        _import_table(target, headers, rows, summary)
        summary["details"].append(f"Imported CSV '{name}' as {target}.")
        return summary

    if ext == ".xlsx":
        headers, rows = _read_xlsx_bytes(raw)
        target = _detect_target(name, headers) if target_choice == "auto" else target_choice
        if not target:
            raise ValueError("Could not detect data type from Excel sheet. Please select a Data Type.")
        _import_table(target, headers, rows, summary)
        summary["details"].append(f"Imported Excel '{name}' as {target}.")
        return summary

    if ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            names = zf.namelist()
            if "clinic_backup.json" in names:
                json_text = zf.read("clinic_backup.json").decode("utf-8")
                for deser in serializers.deserialize("json", json_text):
                    model = deser.object.__class__
                    pk = deser.object.pk
                    # Skip any existing record by primary key to prevent overwriting/duplicating
                    if pk is not None and model.objects.filter(pk=pk).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    # Also guard unique natural fields for Patient/Holiday/Invoice/Template
                    if model is Patient and deser.object.abha_id and Patient.objects.filter(abha_id=deser.object.abha_id).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    if model is Patient and Patient.objects.filter(uhid=deser.object.uhid).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    if model is Holiday and Holiday.objects.filter(date=deser.object.date).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    if model is Invoice and Invoice.objects.filter(invoice_number=deser.object.invoice_number).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    if model is ClinicHoursTemplate and ClinicHoursTemplate.objects.filter(name=deser.object.name).exists():
                        summary["duplicates"] += 1
                        summary["skipped"] += 1
                        continue
                    deser.save()
                    summary["created"] += 1
                summary["details"].append(f"Processed clinic_backup.json inside '{name}' (duplicates skipped).")
                return summary

            ordered = []
            for key in ("patients", "holidays", "appointments", "visits", "invoices"):
                for zn in names:
                    if zn.lower().endswith(".csv") and _detect_target(zn, []) == key:
                        ordered.append((key, zn))
            for key, zn in ordered:
                headers, rows = _read_csv_bytes(zf.read(zn))
                _import_table(key, headers, rows, summary)
                summary["details"].append(f"Imported '{zn}' as {key}.")
            if not ordered:
                raise ValueError("ZIP file did not contain clinic_backup.json or recognized CSV files.")
            return summary

    raise ValueError("Unsupported file type. Please upload a .csv, .xlsx, or .zip file.")
