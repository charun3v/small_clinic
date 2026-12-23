from django.contrib import admin

from .models import Invoice


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "patient", "total_amount", "payment_status", "payment_mode", "created_at")
    list_filter = ("payment_status", "payment_mode")
    search_fields = ("invoice_number", "patient__full_name", "patient__uhid")
