from decimal import Decimal

from django.conf import settings
from django.db import models

from clinical.models import Visit
from patients.models import Patient


class Invoice(models.Model):
    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMode(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"
        CARD = "CARD", "Card"
        OTHER = "OTHER", "Other"

    invoice_number = models.CharField(max_length=24, unique=True, editable=False)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="invoices")
    visit = models.ForeignKey(Visit, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")

    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    investigation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    other_charges = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), editable=False)

    payment_status = models.CharField(max_length=15, choices=PaymentStatus.choices, default=PaymentStatus.PAID)
    payment_mode = models.CharField(max_length=15, choices=PaymentMode.choices, default=PaymentMode.CASH)
    notes = models.CharField(max_length=255, blank=True, help_text="e.g. Lab tests billed, follow-up waiver.")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.invoice_number} - {self.patient.full_name} (₹{self.total_amount})"

    def save(self, *args, **kwargs):
        subtotal = (self.consultation_fee or 0) + (self.investigation_fee or 0) + (self.other_charges or 0)
        self.total_amount = max(Decimal("0.00"), subtotal - (self.discount or 0))
        if not self.invoice_number:
            last = Invoice.objects.order_by("-id").values_list("id", flat=True).first() or 0
            candidate = last + 1
            while Invoice.objects.filter(invoice_number=f"INV-{candidate:04d}").exists():
                candidate += 1
            self.invoice_number = f"INV-{candidate:04d}"
        super().save(*args, **kwargs)
