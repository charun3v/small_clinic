from django.conf import settings
from django.db import models

from appointments.models import Appointment
from patients.models import Patient


class Visit(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="visits")
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="visits",
    )
    attending_doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["DOCTOR", "CONSULTANT"]},
        related_name="attended_visits",
        verbose_name="Doctor / Consultant",
    )
    visit_date = models.DateTimeField(auto_now_add=True)
    consult_date = models.DateField(null=True, blank=True, verbose_name="Date of Consult")
    updated_at = models.DateTimeField(auto_now=True)

    # Vitals (Nurse, Doctor, Consultant, Admin)
    blood_pressure = models.CharField(max_length=20, blank=True, help_text="e.g. 120/80 mmHg")
    pulse_bpm = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Pulse (bpm)")
    temperature_f = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True, verbose_name="Temp (°F)")
    spo2_percent = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="SpO₂ (%)")
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="Weight (kg)")
    height_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, verbose_name="Height (cm)")

    # Clinical Details (Doctor, Consultant, Admin)
    history = models.TextField(blank=True, verbose_name="History")
    chief_complaints = models.TextField(blank=True, verbose_name="Clinical Details / Complaints")
    examination_notes = models.TextField(blank=True, verbose_name="Examination Findings")
    investigation_ordered = models.TextField(blank=True, verbose_name="Investigation Ordered")
    impression = models.TextField(blank=True, verbose_name="Impression")
    plan = models.TextField(blank=True, verbose_name="Plan/Discussion")
    advice = models.TextField(blank=True, verbose_name="Advice")
    follow_up_plan = models.TextField(blank=True, verbose_name="Follow-up Plan")
    follow_up_date = models.DateField(null=True, blank=True, verbose_name="Next Follow-up Date")

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_visits",
    )

    class Meta:
        ordering = ["-visit_date"]

    def __str__(self):
        return f"Visit #{self.pk} - {self.patient.full_name} ({self.visit_date:%d-%b-%Y})"
