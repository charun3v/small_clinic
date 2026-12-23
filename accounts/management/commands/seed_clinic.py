from datetime import date, time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment, ClinicHours, ClinicHoursTemplate, Holiday
from appointments.services import is_time_within_clinic_hours
from billing.models import Invoice
from clinical.models import Visit
from patients.models import Patient


class Command(BaseCommand):
    help = "Seed initial RBAC staff accounts, clinic hours, holidays, and sample clinic data."

    def handle(self, *args, **options):
        # 1. RBAC Staff accounts
        staff_specs = [
            ("admin", User.Role.ADMIN, "Clinic", "Admin", "", "", True),
            ("doctor", User.Role.DOCTOR, "Ananya", "Rao", "General Physician", "MCI-45210", False),
            ("consultant", User.Role.CONSULTANT, "Vikram", "Mehta", "Internal Medicine", "MCI-38904", False),
            ("nurse", User.Role.NURSE, "Priya", "Nair", "Staff Nurse", "", False),
            ("cashier", User.Role.CASHIER, "Rohan", "Verma", "Front Desk & Billing", "", False),
        ]
        created_users = {}
        for username, role, first, last, spec, reg, is_su in staff_specs:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "role": role,
                    "first_name": first,
                    "last_name": last,
                    "specialization": spec,
                    "registration_number": reg,
                    "is_staff": is_su,
                    "is_superuser": is_su,
                },
            )
            if created:
                user.set_password("clinic123")
                user.save()
                self.stdout.write(self.style.SUCCESS(f"Created user: {username} ({role})"))
            created_users[username] = user

        # 2. Default Working Hour Templates & Active Clinic Hours
        default_tpl, _ = ClinicHoursTemplate.objects.get_or_create(
            name="Default Clinic Hours",
            defaults={
                "description": "Main outpatient schedule",
                "is_default": True,
            },
        )
        # Attach any legacy un-templated shifts to Default Clinic Hours
        ClinicHours.objects.filter(template__isnull=True).update(template=default_tpl)

        if not default_tpl.shifts.exists():
            for day in range(0, 5):  # Mon-Fri
                ClinicHours.objects.create(
                    template=default_tpl,
                    day_of_week=day,
                    shift_label="Morning",
                    start_time=time(9, 0),
                    end_time=time(13, 0),
                    is_active=True,
                )
                ClinicHours.objects.create(
                    template=default_tpl,
                    day_of_week=day,
                    shift_label="Evening",
                    start_time=time(16, 0),
                    end_time=time(20, 0),
                    is_active=True,
                )
            ClinicHours.objects.create(
                template=default_tpl,
                day_of_week=5,  # Saturday
                shift_label="Morning",
                start_time=time(9, 0),
                end_time=time(13, 0),
                is_active=True,
            )
            self.stdout.write(self.style.SUCCESS("Seeded default weekly clinic hours (Mon-Sat)."))

        # Example doctor-specific template: "UB Evening" (15:30 - 19:00)
        ub_tpl, ub_created = ClinicHoursTemplate.objects.get_or_create(
            name="UB Evening",
            defaults={
                "doctor": created_users["consultant"],
                "description": "Evening session 15:30 to 19:00",
                "is_default": False,
            },
        )
        if ub_created:
            for day in range(0, 6):  # Mon-Sat
                ClinicHours.objects.create(
                    template=ub_tpl,
                    day_of_week=day,
                    shift_label="Evening",
                    start_time=time(15, 30),
                    end_time=time(19, 0),
                    is_active=True,
                )
            self.stdout.write(self.style.SUCCESS("Seeded 'UB Evening' template (15:30-19:00)."))

        # 3. Sample Holidays
        year = timezone.localdate().year
        sample_holidays = [
            (date(year, 1, 26), "Republic Day", True),
            (date(year, 8, 15), "Independence Day", True),
            (date(year, 10, 2), "Gandhi Jayanti", True),
        ]
        for h_date, h_name, recurring in sample_holidays:
            Holiday.objects.get_or_create(
                date=h_date,
                defaults={"name": h_name, "recurring_yearly": recurring},
            )

        # 4. Sample Patients with ABHA IDs
        p1, p1_created = Patient.objects.get_or_create(
            abha_id="91-1234-5678-9012",
            defaults={
                "full_name": "Suresh Kulkarni",
                "age": 48,
                "gender": Patient.Gender.MALE,
                "phone": "9876543210",
                "address": "14 MG Road, Near Central Park",
                "abha_address": "suresh.kulkarni@abdm",
                "abha_verified": True,
                "blood_group": "O+",
                "registered_by": created_users["nurse"],
            },
        )
        p2, _ = Patient.objects.get_or_create(
            abha_id="91-9876-5432-1098",
            defaults={
                "full_name": "Meera Sharma",
                "age": 34,
                "gender": Patient.Gender.FEMALE,
                "phone": "9123456780",
                "address": "22 Lakeview Apartments",
                "abha_address": "meera.sharma@abdm",
                "abha_verified": False,
                "blood_group": "B+",
                "allergies": "Penicillin",
                "registered_by": created_users["cashier"],
            },
        )

        # 5. Sample Visit & Invoice
        if p1_created and not Visit.objects.exists():
            visit = Visit.objects.create(
                patient=p1,
                attending_doctor=created_users["doctor"],
                recorded_by=created_users["doctor"],
                blood_pressure="132/84",
                pulse_bpm=78,
                temperature_f=Decimal("98.6"),
                spo2_percent=98,
                weight_kg=Decimal("74.5"),
                height_cm=Decimal("172.0"),
                chief_complaints="Mild fatigue and intermittent headache for 4 days.",
                examination_notes="Chest clear, CVS normal, no focal neurological deficit.",
                investigation_ordered="CBC, Fasting Blood Sugar, HbA1c, Lipid Profile",
                impression="Suspected essential hypertension / rule out diabetes.",
                plan="Tab. Paracetamol 500mg SOS for headache.\nStart home BP charting morning and evening for 7 days.",
                advice="Low-salt diet, adequate hydration, avoid excess caffeine. Seek urgent care for severe headache or vision changes.",
                follow_up_plan="Review in 7 days with blood test reports and BP log.",
                follow_up_date=timezone.localdate() + timezone.timedelta(days=7),
            )
            Invoice.objects.create(
                patient=p1,
                visit=visit,
                consultation_fee=Decimal("500.00"),
                investigation_fee=Decimal("0.00"),
                other_charges=Decimal("0.00"),
                discount=Decimal("0.00"),
                payment_status=Invoice.PaymentStatus.PAID,
                payment_mode=Invoice.PaymentMode.UPI,
                notes="OPD Consultation Fee",
                created_by=created_users["cashier"],
            )

        # 6. Sample Appointment (only if today or next open day has a slot)
        if not Appointment.objects.exists():
            target = timezone.localdate()
            for offset in range(7):
                candidate = target + timezone.timedelta(days=offset)
                ok, _ = is_time_within_clinic_hours(candidate, time(10, 30))
                if ok:
                    Appointment.objects.create(
                        patient=p2,
                        patient_name=p2.full_name,
                        age=p2.age,
                        phone=p2.phone,
                        address=p2.address,
                        appointment_date=candidate,
                        appointment_time=time(10, 30),
                        assigned_to=created_users["consultant"],
                        reason="Routine checkup",
                        status=Appointment.Status.BOOKED,
                        created_by=created_users["cashier"],
                    )
                    break

        self.stdout.write(self.style.SUCCESS("Clinic seed completed successfully!"))
