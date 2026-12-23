import os
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models


def normalize_abha_id(value: str) -> str:
    """Format 14-digit ABHA number as XX-XXXX-XXXX-XXXX."""
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return ""
    if len(digits) != 14:
        raise ValidationError("ABHA ID must contain exactly 14 digits (e.g. 91-1234-5678-9012).")
    return f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:]}"


def validate_abha_address(value: str):
    if not value:
        return
    if not re.match(r"^[a-zA-Z0-9._-]{3,64}@(abdm|sbx)$", value.strip()):
        raise ValidationError("ABHA Address must end with @abdm or @sbx (e.g. ravi.kumar@abdm).")


def scan_upload_path(instance, filename):
    uhid = instance.patient.uhid or f"patient_{instance.patient_id}"
    return os.path.join("scans", uhid, filename)


def validate_file_size(file_obj):
    max_mb = 10
    if file_obj and file_obj.size > max_mb * 1024 * 1024:
        raise ValidationError(f"File size must not exceed {max_mb} MB.")


class Patient(models.Model):
    class Gender(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    uhid = models.CharField(
        max_length=20,
        unique=True,
        editable=False,
        verbose_name="Patient ID (UHID)",
    )
    full_name = models.CharField(max_length=150)
    age = models.PositiveSmallIntegerField(help_text="Age in years.")
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=Gender.choices, default=Gender.MALE)
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True)

    # ABHA (Ayushman Bharat Health Account) Integration fields
    abha_id = models.CharField(
        max_length=17,
        blank=True,
        unique=True,
        null=True,
        verbose_name="ABHA Number (14-digit)",
        help_text="Format: XX-XXXX-XXXX-XXXX (14 digits).",
    )
    abha_address = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="ABHA Address",
        help_text="Optional PHR address (e.g. patient.name@abdm).",
        validators=[validate_abha_address],
    )
    abha_verified = models.BooleanField(
        default=False,
        verbose_name="ABHA Card Sighted / Checked",
    )

    blood_group = models.CharField(max_length=10, blank=True)
    allergies = models.TextField(blank=True, help_text="Known drug or food allergies.")
    emergency_contact = models.CharField(max_length=100, blank=True, verbose_name="Emergency Contact Name")
    emergency_contact_phone = models.CharField(
        max_length=12, blank=True, verbose_name="Emergency Contact Number"
    )

    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registered_patients",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.uhid})"

    def clean(self):
        if self.abha_id:
            self.abha_id = normalize_abha_id(self.abha_id)
        else:
            self.abha_id = None
        if self.abha_address:
            self.abha_address = self.abha_address.strip().lower()

    def save(self, *args, **kwargs):
        if self.abha_id:
            self.abha_id = normalize_abha_id(self.abha_id)
        else:
            self.abha_id = None
        is_new = self.pk is None
        if is_new and not self.uhid:
            # Generate unique sequential-style UHID after getting DB pk or using max id
            last = Patient.objects.order_by("-id").values_list("id", flat=True).first() or 0
            candidate = last + 1
            while Patient.objects.filter(uhid=f"CLN-{candidate:04d}").exists():
                candidate += 1
            self.uhid = f"CLN-{candidate:04d}"
        super().save(*args, **kwargs)


class PatientDocument(models.Model):
    class Category(models.TextChoices):
        INVESTIGATION = "INVESTIGATION", "Investigation Report / Scan"
        PATIENT_ID = "PATIENT_ID", "Patient ID / Demographics Scan"
        ABHA_CARD = "ABHA_CARD", "ABHA Card Scan"
        PRESCRIPTION = "PRESCRIPTION", "Previous Prescription"
        OTHER = "OTHER", "Other Document"

    NON_CLINICAL_CATEGORIES = (Category.PATIENT_ID, Category.ABHA_CARD, Category.OTHER)

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="documents")
    visit = models.ForeignKey(
        "clinical.Visit",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scans",
        help_text="Optional: link this investigation scan to a specific visit.",
    )
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.INVESTIGATION)
    title = models.CharField(max_length=150, help_text="e.g. CBC Report, Chest X-Ray, Aadhaar / ABHA Card.")
    file = models.FileField(
        upload_to=scan_upload_path,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp", "pdf"]),
            validate_file_size,
        ],
    )
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_scans",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.title} - {self.patient.full_name}"

    @property
    def is_image(self):
        ext = os.path.splitext(self.file.name)[1].lower()
        return ext in (".jpg", ".jpeg", ".png", ".webp")

    @property
    def is_pdf(self):
        return os.path.splitext(self.file.name)[1].lower() == ".pdf"
