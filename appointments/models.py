from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from patients.models import Patient


class ClinicHours(models.Model):
    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    day_of_week = models.PositiveSmallIntegerField(choices=DayOfWeek.choices)
    shift_label = models.CharField(
        max_length=50,
        blank=True,
        help_text="Optional label, e.g. Morning, Evening, or leave blank for Full Day.",
    )
    start_time = models.TimeField(verbose_name="From Time")
    end_time = models.TimeField(verbose_name="To Time")
    is_active = models.BooleanField(default=True, verbose_name="Open")

    class Meta:
        ordering = ["day_of_week", "start_time"]
        verbose_name = "Clinic Hours"
        verbose_name_plural = "Clinic Hours"

    def __str__(self):
        status = "Open" if self.is_active else "Closed"
        label = f" [{self.shift_label}]" if self.shift_label else ""
        return f"{self.get_day_of_week_display()}{label}: {self.start_time:%H:%M} - {self.end_time:%H:%M} ({status})"

    def clean(self):
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError("End time ('To') must be later than start time ('From').")


class Holiday(models.Model):
    date = models.DateField(unique=True)
    name = models.CharField(max_length=120, verbose_name="Holiday / Reason")
    recurring_yearly = models.BooleanField(
        default=False,
        help_text="Repeat this holiday every year on the same month and day.",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} - {self.name}"


class Appointment(models.Model):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CHECKED_IN = "CHECKED_IN", "Checked In"
        IN_CONSULTATION = "IN_CONSULTATION", "In Consultation"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No Show"

    # Optional link to registered patient (can book first, register later)
    patient = models.ForeignKey(
        Patient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
        help_text="Optional: select an existing registered patient to auto-fill details.",
    )

    # Required booking details per specification
    patient_name = models.CharField(max_length=150, verbose_name="Name")
    age = models.PositiveSmallIntegerField(verbose_name="Age")
    address = models.TextField(verbose_name="Address")
    phone = models.CharField(max_length=20, verbose_name="Phone Number")

    appointment_date = models.DateField(verbose_name="Appointment Date")
    appointment_time = models.TimeField(verbose_name="Booked Appointment Time")

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["DOCTOR", "CONSULTANT"]},
        related_name="assigned_appointments",
        verbose_name="Doctor / Consultant",
    )
    reason = models.CharField(max_length=255, blank=True, verbose_name="Reason for Visit")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.BOOKED)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_appointments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["appointment_date", "appointment_time"]

    def __str__(self):
        return f"{self.patient_name} — {self.appointment_date} {self.appointment_time:%H:%M}"
