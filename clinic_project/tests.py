import tempfile
import zipfile
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from appointments.export_service import is_auto_export_due, make_export_filename, run_export
from appointments.models import Appointment, ClinicHours, ClinicHoursTemplate, ClinicSettings, ExportLog, ExportSettings, Holiday
from appointments.services import build_month_calendar, get_slots_for_date
from clinical.models import Visit
from patients.models import Patient, PatientDocument, normalize_abha_id


class ClinicAppTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("adm", password="pw", role=User.Role.ADMIN)
        self.doctor = User.objects.create_user("doc", password="pw", role=User.Role.DOCTOR)
        self.consultant = User.objects.create_user("con", password="pw", role=User.Role.CONSULTANT)
        self.nurse = User.objects.create_user("nur", password="pw", role=User.Role.NURSE)
        self.cashier = User.objects.create_user("csh", password="pw", role=User.Role.CASHIER)

        ClinicSettings.get_solo()

        # Open Monday 09:00-13:00
        ClinicHours.objects.create(
            day_of_week=0, shift_label="Morning", start_time=time(9, 0), end_time=time(13, 0), is_active=True
        )
        # Holiday on a specific Monday
        Holiday.objects.create(date=date(2026, 12, 28), name="Annual Maintenance", recurring_yearly=False)

        self.patient = Patient.objects.create(
            full_name="Test Patient",
            age=40,
            gender=Patient.Gender.MALE,
            phone="9999988888",
            address="123 Clinic Lane",
            abha_id="91112233445566",
            abha_address="test.user@abdm",
        )

    def test_abha_formatting_and_validation(self):
        self.assertEqual(self.patient.abha_id, "91-1122-3344-5566")
        self.assertEqual(normalize_abha_id("91 1234 5678 9012"), "91-1234-5678-9012")
        with self.assertRaises(Exception):
            normalize_abha_id("12345")

    def test_rbac_access_matrix(self):
        # User management & settings: only Admin
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("clinic_settings")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("clinic_settings")).status_code, 200)

        # Clinic hours edit: only Admin
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("clinic_hours_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("holiday_create")).status_code, 403)

        # Clinical visits list: Cashier blocked; Vitals entry: Cashier & Nurse allowed (vitals only)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("visit_list")).status_code, 403)
        cashier_vitals = self.client.get(reverse("visit_create", args=[self.patient.pk]))
        self.assertEqual(cashier_vitals.status_code, 200)
        self.assertNotContains(cashier_vitals, 'name="history"')
        self.assertNotContains(cashier_vitals, 'name="chief_complaints"')
        self.assertNotContains(cashier_vitals, 'name="plan"')
        self.assertContains(cashier_vitals, 'name="blood_pressure"')

        self.client.force_login(self.nurse)
        nurse_vitals = self.client.get(reverse("visit_create", args=[self.patient.pk]))
        self.assertEqual(nurse_vitals.status_code, 200)
        self.assertNotContains(nurse_vitals, 'name="chief_complaints"')
        self.assertNotContains(nurse_vitals, 'name="impression"')

        # Billing: Nurse blocked, Cashier allowed
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(reverse("invoice_list")).status_code, 403)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("invoice_create")).status_code, 200)

    def test_booking_validates_clinic_hours_holidays_and_calendar_full(self):
        self.client.force_login(self.cashier)

        # Calendar page starts on Sunday and shows 1 consult time = 10 mins
        cal_page = self.client.get(reverse("appointment_create") + "?year=2026&month=12")
        self.assertEqual(cal_page.status_code, 200)
        self.assertContains(cal_page, "1 consult time = 10 mins")
        self.assertEqual(cal_page.context["calendar"]["day_headers"][0], "Sun")

        # Valid booking with optional address/pincode omitted and consult_units=2
        resp = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Walkin Patient",
                "age": 30,
                "phone": "8888877777",
                "pincode": "560001",
                "appointment_date": "2026-12-21",
                "appointment_time": "10:00",
                "consult_units": 2,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 1)

        # Overlapping slot at 10:10 should be blocked (10:00 with 2x10m covers 10:00-10:20)
        resp_overlap = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Overlap Patient",
                "age": 25,
                "phone": "7777766666",
                "appointment_date": "2026-12-21",
                "appointment_time": "10:10",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_overlap.status_code, 200)
        self.assertContains(resp_overlap, "overlaps")

        # Outside clinic hours -> rejected
        resp_late = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Late Patient",
                "age": 30,
                "phone": "8888877777",
                "appointment_date": "2026-12-21",
                "appointment_time": "15:00",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_late.status_code, 200)
        self.assertContains(resp_late, "outside active hours")

        # Holiday -> rejected
        resp_hol = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Holiday Patient",
                "age": 30,
                "phone": "8888877777",
                "appointment_date": "2026-12-28",
                "appointment_time": "10:00",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_hol.status_code, 200)
        self.assertContains(resp_hol, "Annual Maintenance")

        # Closed day (Sunday) -> rejected
        resp_sun = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Sunday Patient",
                "age": 30,
                "phone": "8888877777",
                "appointment_date": "2026-12-27",
                "appointment_time": "10:00",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_sun.status_code, 200)
        self.assertContains(resp_sun, "closed on Sundays")

        # Full day orange outline detection (use Tuesday with 20 min shift & 10 min slots = 2 slots)
        ClinicHours.objects.create(
            day_of_week=1, shift_label="Test", start_time=time(10, 0), end_time=time(10, 20), is_active=True
        )
        Appointment.objects.create(
            patient_name="Full Slot",
            age=22,
            phone="9999900000",
            appointment_date=date(2026, 12, 22),
            appointment_time=time(10, 0),
            consult_units=2,
            status=Appointment.Status.BOOKED,
        )
        day_info = get_slots_for_date(date(2026, 12, 22))
        self.assertTrue(day_info["is_full"])
        cal = build_month_calendar(2026, 12, date(2026, 12, 22))
        tue_cells = [d for w in cal["weeks"] for d in w if d["date"] == date(2026, 12, 22)]
        self.assertTrue(tue_cells[0]["is_full"])

    def test_admin_can_edit_clinic_settings(self):
        # Admin settings updates consult time & max_booking_days
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("clinic_settings"),
            {
                "clinic_name": "Sunrise Clinic",
                "clinic_subtitle": "Family Care",
                "clinic_address": "100 Health Ave",
                "clinic_phone": "9000011111",
                "consult_time_minutes": 15,
                "max_booking_days": 7,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Sunrise Clinic")
        cfg = ClinicSettings.get_solo()
        self.assertEqual(cfg.consult_time_minutes, 15)
        self.assertEqual(cfg.max_booking_days, 7)

        # Calendar now shows only 7 active days in window
        cal_page = self.client.get(reverse("appointment_create"))
        in_window_days = [d for w in cal_page.context["calendar"]["weeks"] for d in w if d["in_window"]]
        self.assertEqual(len(in_window_days), 7)

        # Booking beyond 7 days from today is rejected
        far_resp = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Too Far",
                "age": 30,
                "phone": "9000022222",
                "appointment_date": "2099-01-01",
                "appointment_time": "10:00",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(far_resp.status_code, 200)
        self.assertContains(far_resp, "up to 7 days from today")

    def test_working_hour_templates_and_booking(self):
        # Create "UB Evening" template (15:30 - 19:00) for Consultant
        self.client.force_login(self.admin)
        self.client.post(
            reverse("template_create"),
            {"name": "UB Evening", "doctor": self.consultant.pk, "description": "Evening clinic"},
        )
        tpl = ClinicHoursTemplate.objects.get(name="UB Evening")
        self.client.post(
            reverse("template_quick_apply", args=[tpl.pk]),
            {"days": ["0", "2"], "shift_label": "Evening", "start_time": "15:30", "end_time": "19:00", "is_active": "on"},
        )
        self.assertEqual(tpl.shifts.count(), 2)

        # Booking calendar with UB Evening selected shows 15:30 slots, not 09:00
        cal_resp = self.client.get(reverse("appointment_create") + f"?year=2026&month=12&template={tpl.pk}")
        self.assertEqual(cal_resp.status_code, 200)
        self.assertContains(cal_resp, "UB Evening")
        self.assertContains(cal_resp, "15:30")

        # Morning time rejected under UB Evening template
        bad_resp = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Morning Caller",
                "age": 35,
                "phone": "9876500001",
                "schedule_template": tpl.pk,
                "appointment_date": "2026-12-21",
                "appointment_time": "09:30",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, "UB Evening")

        # 15:30 valid under UB Evening template
        ok_resp = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Evening Patient",
                "age": 35,
                "phone": "9876500002",
                "schedule_template": tpl.pk,
                "appointment_date": "2026-12-21",
                "appointment_time": "15:30",
                "consult_units": 1,
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(ok_resp.status_code, 302)
        self.assertTrue(Appointment.objects.filter(patient_name="Evening Patient", schedule_template=tpl).exists())

    def test_doctor_clinical_entry_height_prepop_and_print(self):
        self.client.force_login(self.doctor)
        form_page = self.client.get(reverse("visit_create", args=[self.patient.pk]))
        self.assertEqual(form_page.status_code, 200)
        self.assertNotContains(form_page, 'name="attending_doctor"')
        self.assertContains(form_page, "Plan/Discussion")

        # Missing Date of Consult must be rejected (mandatory)
        blank_date_resp = self.client.post(
            reverse("visit_create", args=[self.patient.pk]),
            {"chief_complaints": "Checkup"},
        )
        self.assertEqual(blank_date_resp.status_code, 200)
        self.assertContains(blank_date_resp, "This field is required")

        # Future Date of Consult must be rejected
        future_resp = self.client.post(
            reverse("visit_create", args=[self.patient.pk]),
            {"consult_date": "2099-01-01", "chief_complaints": "Checkup"},
        )
        self.assertEqual(future_resp.status_code, 200)
        self.assertContains(future_resp, "cannot be in the future")

        # Valid visit with height recorded
        resp = self.client.post(
            reverse("visit_create", args=[self.patient.pk]),
            {
                "consult_date": "2026-12-20",
                "attending_doctor": self.consultant.pk,
                "blood_pressure": "120/80",
                "pulse_bpm": 76,
                "height_cm": "172.5",
                "history": "No known comorbidities.",
                "chief_complaints": "Fever for 2 days",
                "investigation_ordered": "CBC, Dengue NS1",
                "impression": "Acute viral febrile illness",
                "plan": "Tab Paracetamol 500mg TID",
                "advice": "Plenty of fluids, rest",
                "follow_up_plan": "Review after 3 days",
            },
        )
        self.assertEqual(resp.status_code, 302)
        visit = Visit.objects.first()
        self.assertEqual(visit.attending_doctor, self.doctor)

        # Next visit form must prepopulate ONLY height_cm, NOT pulse or BP
        next_form = self.client.get(reverse("visit_create", args=[self.patient.pk]))
        self.assertEqual(next_form.context["form"].initial.get("height_cm"), Decimal("172.5"))
        self.assertIsNone(next_form.context["form"].initial.get("blood_pressure"))
        self.assertIsNone(next_form.context["form"].initial.get("pulse_bpm"))

        # Nurse & Cashier cannot edit existing visit (only Consultant/Doctor/Admin)
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(reverse("visit_edit", args=[visit.pk])).status_code, 403)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("visit_edit", args=[visit.pk])).status_code, 403)

        # Print preview uses Plan/Discussion, History, recorded-only vitals without "Vitals:" label
        self.client.force_login(self.doctor)
        preview = self.client.get(reverse("visit_print", args=[visit.pk]))
        self.assertContains(preview, "Plan/Discussion:</strong>")
        self.assertContains(preview, "History:</strong>")
        self.assertContains(preview, "CBC, Dengue NS1")
        self.assertContains(preview, "Pulse:</strong> 76 bpm")
        self.assertContains(preview, "BP:</strong> 120/80 mmHg")
        self.assertNotContains(preview, "Vitals:</strong>")
        self.assertNotContains(preview, "Temperature:")
        self.assertNotContains(preview, "SpO2:")

    def test_scan_upload_and_cashier_filtering(self):
        fake_pdf = SimpleUploadedFile("report.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        self.client.force_login(self.nurse)
        resp = self.client.post(
            reverse("scan_upload", args=[self.patient.pk]),
            {
                "category": PatientDocument.Category.INVESTIGATION,
                "title": "CBC Report",
                "file": fake_pdf,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "CBC Report")

        self.client.force_login(self.cashier)
        detail = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertEqual(len(detail.context["documents"]), 0)
        self.assertNotContains(detail, "CBC Report")

        for doc in PatientDocument.objects.all():
            doc.file.delete(save=False)

    def test_manual_and_auto_export_two_folders_and_filename_format(self):
        # Verify filename strictly matches dd_mm_yyyy_mm_hh.zip
        sample_dt = datetime(2026, 12, 24, 17, 5)  # 24 Dec 2026, 17:05 -> 24_12_2026_05_17.zip
        self.assertEqual(make_export_filename(sample_dt), "24_12_2026_05_17.zip")

        # RBAC: non-admin blocked
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(reverse("export_settings")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("export_settings")).status_code, 200)

        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            cfg = ExportSettings.get_solo()
            cfg.destination_folder_1 = d1
            cfg.destination_folder_2 = d2
            cfg.auto_export_enabled = True
            cfg.frequency = ExportSettings.Frequency.DAILY
            cfg.export_time = time(17, 0)
            cfg.last_auto_export_at = None
            cfg.save()

            # Auto export due check
            tz = timezone.get_current_timezone()
            self.assertFalse(is_auto_export_due(cfg, datetime(2026, 12, 24, 16, 59, tzinfo=tz)))
            self.assertTrue(is_auto_export_due(cfg, datetime(2026, 12, 24, 17, 5, tzinfo=tz)))

            # Manual export writes valid ZIP to BOTH destination folders
            log, _, fname = run_export(trigger=ExportLog.Trigger.MANUAL, user=self.admin)
            self.assertTrue(log.success)
            for folder in (d1, d2):
                zip_path = Path(folder) / fname
                self.assertTrue(zip_path.exists())
                with zipfile.ZipFile(zip_path, "r") as zf:
                    names = zf.namelist()
                    self.assertIn("patients.csv", names)
                    self.assertIn("clinical_visits.csv", names)
                    self.assertIn("clinic_backup.json", names)

            # Download endpoint returns ZIP
            dl = self.client.get(reverse("export_download"))
            self.assertEqual(dl.status_code, 200)
            self.assertEqual(dl["Content-Type"], "application/zip")

    def test_data_import_csv_excel_and_zip(self):
        import io
        import openpyxl

        # Non-admin blocked from import
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.post(reverse("data_import")).status_code, 403)

        self.client.force_login(self.admin)
        page = self.client.get(reverse("export_settings"))
        self.assertContains(page, "Data Transfer")
        self.assertContains(page, "Data Import")

        # 1. CSV import (patients) + duplicate rejection
        csv_data = (
            "Full Name,Age,Gender,Phone,ABHA ID,Emergency Contact Number\n"
            "CSV Patient,29,Female,9111122222,91-2222-3333-4444,9888877777\n"
        ).encode("utf-8")
        r_csv = self.client.post(
            reverse("data_import"),
            {"target": "auto", "file": SimpleUploadedFile("patients.csv", csv_data, content_type="text/csv")},
            follow=True,
        )
        self.assertEqual(r_csv.status_code, 200)
        self.assertEqual(Patient.objects.filter(full_name="CSV Patient").count(), 1)
        # Re-importing the exact same CSV must NOT create duplicates
        r_csv_dup = self.client.post(
            reverse("data_import"),
            {"target": "auto", "file": SimpleUploadedFile("patients.csv", csv_data, content_type="text/csv")},
            follow=True,
        )
        self.assertEqual(Patient.objects.filter(full_name="CSV Patient").count(), 1)
        self.assertContains(r_csv_dup, "Duplicates skipped: 1")

        # 2. Excel (.xlsx) import (holidays) + duplicate rejection
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Date", "Holiday", "Recurring Yearly", "Notes"])
        ws.append(["25-Dec-2026", "Christmas", "Yes", "Clinic closed"])
        xbuf = io.BytesIO()
        wb.save(xbuf)
        r_xlsx = self.client.post(
            reverse("data_import"),
            {
                "target": "auto",
                "file": SimpleUploadedFile(
                    "holidays.xlsx",
                    xbuf.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(r_xlsx.status_code, 200)
        self.assertTrue(Holiday.objects.filter(date=date(2026, 12, 25), name="Christmas").exists())
        r_xlsx_dup = self.client.post(
            reverse("data_import"),
            {
                "target": "auto",
                "file": SimpleUploadedFile(
                    "holidays.xlsx",
                    xbuf.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(Holiday.objects.filter(date=date(2026, 12, 25)).count(), 1)
        self.assertContains(r_xlsx_dup, "Duplicates skipped: 1")

        # 3. Exported ZIP round-trip import (skips duplicates when already present)
        from appointments.export_service import build_export_zip_bytes

        zbytes = build_export_zip_bytes()
        Patient.objects.filter(full_name="CSV Patient").delete()
        r_zip = self.client.post(
            reverse("data_import"),
            {"target": "auto", "file": SimpleUploadedFile("backup.zip", zbytes, content_type="application/zip")},
            follow=True,
        )
        self.assertEqual(r_zip.status_code, 200)
        self.assertEqual(Patient.objects.filter(full_name="CSV Patient").count(), 1)
        # Second import of same ZIP skips everything as duplicates
        r_zip_dup = self.client.post(
            reverse("data_import"),
            {"target": "auto", "file": SimpleUploadedFile("backup.zip", zbytes, content_type="application/zip")},
            follow=True,
        )
        self.assertContains(r_zip_dup, "Added: 0")

        # 4. CSV template download
        tpl_resp = self.client.get(reverse("csv_template_download", args=["patients"]))
        self.assertEqual(tpl_resp.status_code, 200)
        self.assertIn("text/csv", tpl_resp["Content-Type"])
        self.assertIn("patients_template.csv", tpl_resp["Content-Disposition"])
        self.assertContains(tpl_resp, "ABHA ID")
