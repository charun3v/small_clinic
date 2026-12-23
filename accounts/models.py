from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        DOCTOR = "DOCTOR", "Doctor"
        CONSULTANT = "CONSULTANT", "Consultant"
        CASHIER = "CASHIER", "Cashier"
        NURSE = "NURSE", "Nurse"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.NURSE,
        help_text="Role controlling access across the clinic software.",
    )
    phone = models.CharField(max_length=20, blank=True)
    specialization = models.CharField(
        max_length=100,
        blank=True,
        help_text="Optional (e.g. General Physician, Pediatrics, Cardiology).",
    )
    qualification = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Doctor Qualification",
        help_text="e.g. MBBS, MD (General Medicine)",
    )
    designation = models.TextField(
        blank=True,
        verbose_name="Designation",
        help_text="Can be multi-line (e.g. Consultant Physician\nDept. of Internal Medicine).",
    )
    registration_number = models.CharField(
        max_length=60,
        blank=True,
        verbose_name="Medical Council (MC) Number",
        help_text="Accepts letters, digits, and special characters (e.g. KMC/2018-45210).",
    )

    class Meta:
        ordering = ["role", "first_name", "username"]

    def __str__(self):
        name = self.get_full_name() or self.username
        return f"{name} ({self.get_role_display()})"

    @property
    def display_name(self):
        full = self.get_full_name()
        if full:
            if self.role in (self.Role.DOCTOR, self.Role.CONSULTANT) and not full.lower().startswith("dr."):
                return f"Dr. {full}"
            return full
        return self.username

    @property
    def is_admin_role(self):
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def is_clinician(self):
        return self.is_admin_role or self.role in (self.Role.DOCTOR, self.Role.CONSULTANT)

    @property
    def can_enter_vitals(self):
        return self.is_admin_role or self.role in (
            self.Role.DOCTOR,
            self.Role.CONSULTANT,
            self.Role.NURSE,
            self.Role.CASHIER,
        )

    @property
    def can_view_clinical(self):
        return self.is_admin_role or self.role in (self.Role.DOCTOR, self.Role.CONSULTANT, self.Role.NURSE)

    @property
    def can_edit_clinical(self):
        return self.is_admin_role or self.role in (self.Role.DOCTOR, self.Role.CONSULTANT)

    @property
    def can_manage_scans(self):
        return self.is_admin_role or self.role in (
            self.Role.DOCTOR,
            self.Role.CONSULTANT,
            self.Role.NURSE,
            self.Role.CASHIER,
        )

    @property
    def can_manage_clinical_scans(self):
        return self.is_admin_role or self.role in (self.Role.DOCTOR, self.Role.CONSULTANT, self.Role.NURSE)

    @property
    def can_view_billing(self):
        return self.is_admin_role or self.role in (self.Role.CASHIER, self.Role.DOCTOR, self.Role.CONSULTANT)

    @property
    def can_manage_billing(self):
        return self.is_admin_role or self.role == self.Role.CASHIER

    @property
    def can_manage_schedule(self):
        return self.is_admin_role

    @property
    def can_manage_users(self):
        return self.is_admin_role
