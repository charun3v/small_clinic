from datetime import date, time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from appointments.models import Appointment, ClinicHours, Holiday
from clinical.models import Visit
from patients.models import Patient, PatientDocument, normalize_abha_id


class ClinicAppTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("adm", password="pw", role=User.Role.ADMIN)
        self.doctor = User.objects.create_user("doc", password="pw", role=User.Role.DOCTOR)
        self.consultant = User.objects.create_user("con", password="pw", role=User.Role.CONSULTANT)
        self.nurse = User.objects.create_user("nur", password="pw", role=User.Role.NURSE)
        self.cashier = User.objects.create_user("csh", password="pw", role=User.Role.CASHIER)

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
        # User management: only Admin
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 200)

        # Clinic hours edit: only Admin
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("clinic_hours_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("holiday_create")).status_code, 403)

        # Clinical visits: Cashier blocked, Nurse allowed (vitals only)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("visit_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("visit_create", args=[self.patient.pk])).status_code, 403)
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(reverse("visit_create", args=[self.patient.pk])).status_code, 200)

        # Billing: Nurse blocked, Cashier allowed
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(reverse("invoice_list")).status_code, 403)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("invoice_create")).status_code, 200)

    def test_booking_validates_clinic_hours_and_holidays(self):
        self.client.force_login(self.cashier)
        # Valid Monday 2026-12-21 at 10:00
        resp = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Walkin Patient",
                "age": 30,
                "phone": "8888877777",
                "address": "45 Park Street",
                "appointment_date": "2026-12-21",
                "appointment_time": "10:00",
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 1)

        # Outside clinic hours (Monday at 15:00) -> rejected
        resp_late = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Late Patient",
                "age": 30,
                "phone": "8888877777",
                "address": "45 Park Street",
                "appointment_date": "2026-12-21",
                "appointment_time": "15:00",
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_late.status_code, 200)
        self.assertContains(resp_late, "outside active clinic hours")

        # Holiday (Monday 2026-12-28) -> rejected
        resp_hol = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Holiday Patient",
                "age": 30,
                "phone": "8888877777",
                "address": "45 Park Street",
                "appointment_date": "2026-12-28",
                "appointment_time": "10:00",
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_hol.status_code, 200)
        self.assertContains(resp_hol, "Annual Maintenance")

        # Closed day (Sunday 2026-12-27) -> rejected
        resp_sun = self.client.post(
            reverse("appointment_create"),
            {
                "patient_name": "Sunday Patient",
                "age": 30,
                "phone": "8888877777",
                "address": "45 Park Street",
                "appointment_date": "2026-12-27",
                "appointment_time": "10:00",
                "status": Appointment.Status.BOOKED,
            },
        )
        self.assertEqual(resp_sun.status_code, 200)
        self.assertContains(resp_sun, "closed on Sundays")

    def test_doctor_clinical_entry_and_print(self):
        self.client.force_login(self.doctor)
        resp = self.client.post(
            reverse("visit_create", args=[self.patient.pk]),
            {
                "attending_doctor": self.doctor.pk,
                "blood_pressure": "120/80",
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
        self.assertIsNotNone(visit)
        self.assertEqual(visit.impression, "Acute viral febrile illness")
        self.assertContains(self.client.get(reverse("visit_print", args=[visit.pk])), "CBC, Dengue NS1")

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
        self.assertEqual(PatientDocument.objects.count(), 1)

        # Cashier should NOT see clinical investigation scans on patient detail
        self.client.force_login(self.cashier)
        detail = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertEqual(len(detail.context["documents"]), 0)
        self.assertNotContains(detail, "CBC Report")

        # Cleanup uploaded file from media
        for doc in PatientDocument.objects.all():
            doc.file.delete(save=False)
