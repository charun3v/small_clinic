from django.contrib import admin

from .models import Patient, PatientDocument


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("uhid", "full_name", "age", "gender", "phone", "abha_id", "created_at")
    search_fields = ("uhid", "full_name", "phone", "abha_id", "abha_address")
    list_filter = ("gender", "abha_verified")


@admin.register(PatientDocument)
class PatientDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "patient", "category", "uploaded_by", "uploaded_at")
    list_filter = ("category",)
    search_fields = ("title", "patient__full_name", "patient__uhid")
