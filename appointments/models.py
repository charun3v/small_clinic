from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from patients.models import Patient


class ClinicSettings(models.Model):
    """Singleton settings editable by Admin."""

    clinic_name = models.CharField(max_length=150, default=settings.CLINIC_NAME)
    clinic_subtitle = models.CharField(max_length=200, default=settings.CLINIC_SUBTITLE, blank=True)
    clinic_address = models.TextField(default=settings.CLINIC_ADDRESS, blank=True)
    clinic_phone = models.CharField(max_length=40, default=settings.CLINIC_PHONE, blank=True)
    consult_time_minutes = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(5), MaxValueValidator(120)],
        verbose_name="Default Consult Time (minutes)",
        help_text="Length of 1 booking slot in minutes (default: 10 mins).",
    )
    max_booking_days = models.PositiveSmallIntegerField(
        default=14,
        validators=[MinValueValidator(1), MaxValueValidator(180)],
        verbose_name="Max Booking Days from Today",
        help_text="Only this many days from today can be booked and shown on the calendar (default: 14 days).",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Clinic & Booking Settings"
        verbose_name_plural = "Clinic & Booking Settings"

    def __str__(self):
        return f"{self.clinic_name} Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "clinic_name": settings.CLINIC_NAME,
                "clinic_subtitle": settings.CLINIC_SUBTITLE,
                "clinic_address": settings.CLINIC_ADDRESS,
                "clinic_phone": settings.CLINIC_PHONE,
                "consult_time_minutes": 10,
            },
        )
        return obj


class ClinicHoursTemplate(models.Model):
    """Named working hour schedule template (optionally assigned to a specific doctor)."""

    name = models.CharField(
        max_length=100,
        unique=True,
        help_text="e.g. UB Evening, Morning OPD, Dr. Rao Schedule",
    )
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"role__in": ["DOCTOR", "CONSULTANT"]},
        related_name="hour_templates",
        verbose_name="Assigned Doctor / Consultant",
        help_text="Optional: assign to a specific doctor or leave blank for clinic-wide use.",
    )
    description = models.CharField(max_length=200, blank=True)
    is_default = models.BooleanField(default=False, verbose_name="Default template on Booking page")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "name"]
        verbose_name = "Working Hour Template"
        verbose_name_plural = "Working Hour Templates"

    def __str__(self):
        if self.doctor:
            return f"{self.name} ({self.doctor.display_name})"
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            ClinicHoursTemplate.objects.exclude(pk=self.pk).filter(is_default=True).update(is_default=False)


class ClinicHours(models.Model):
    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    template = models.ForeignKey(
        ClinicHoursTemplate,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="shifts",
        verbose_name="Working Hour Template",
    )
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
        t_name = f"{self.template.name} — " if self.template_id else ""
        return f"{t_name}{self.get_day_of_week_display()}{label}: {self.start_time:%H:%M} - {self.end_time:%H:%M} ({status})"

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

    patient = models.ForeignKey(
        Patient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
        help_text="Optional: select an existing registered patient to auto-fill details.",
    )

    patient_name = models.CharField(max_length=150, verbose_name="Name")
    age = models.PositiveSmallIntegerField(verbose_name="Age")
    address = models.TextField(blank=True, verbose_name="Address")
    pincode = models.CharField(max_length=8, blank=True, verbose_name="Pincode")
    phone = models.CharField(max_length=12, verbose_name="Phone Number")

    schedule_template = models.ForeignKey(
        ClinicHoursTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
        verbose_name="Working Hour Template",
    )
    appointment_date = models.DateField(verbose_name="Appointment Date")
    appointment_time = models.TimeField(verbose_name="Booked Appointment Time")
    consult_units = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(24)],
        verbose_name="Consult Time",
    )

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


class ExportSettings(models.Model):
    """Singleton automatic & manual export settings (Admin only)."""

    class Frequency(models.TextChoices):
        DAILY = "DAILY", "Daily"
        WEEKLY = "WEEKLY", "Weekly"
        MONTHLY = "MONTHLY", "Monthly"

    auto_export_enabled = models.BooleanField(default=False, verbose_name="Enable Automatic Export")
    frequency = models.CharField(max_length=15, choices=Frequency.choices, default=Frequency.DAILY)
    weekly_day = models.PositiveSmallIntegerField(
        choices=ClinicHours.DayOfWeek.choices,
        default=ClinicHours.DayOfWeek.SATURDAY,
        verbose_name="Day of Week (for Weekly)",
    )
    monthly_day = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        verbose_name="Day of Month (for Monthly, 1–28)",
    )
    export_time = models.TimeField(default="20:00", verbose_name="Export Time (24-hr)")

    destination_folder_1 = models.CharField(
        max_length=500,
        blank=True,
        verbose_name="Destination Folder 1",
        help_text="Full folder path, e.g. D:\\ClinicBackups\\Primary",
    )
    destination_folder_2 = models.CharField(
        max_length=500,
        blank=True,
        verbose_name="Destination Folder 2",
        help_text="Second backup folder path, e.g. E:\\ClinicBackups\\Secondary",
    )

    last_auto_export_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Data Export Settings"
        verbose_name_plural = "Data Export Settings"

    def __str__(self):
        return f"Export Settings ({self.get_frequency_display()} @ {self.export_time})"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ExportLog(models.Model):
    class Trigger(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        AUTO = "AUTO", "Automatic"

    created_at = models.DateTimeField(auto_now_add=True)
    trigger = models.CharField(max_length=10, choices=Trigger.choices, default=Trigger.MANUAL)
    filename = models.CharField(max_length=120)
    destination_1_status = models.CharField(max_length=400, blank=True)
    destination_2_status = models.CharField(max_length=400, blank=True)
    success = models.BooleanField(default=True)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="export_logs",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.filename} ({self.get_trigger_display()})"
