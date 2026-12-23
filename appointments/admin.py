from django.contrib import admin

from .models import Appointment, ClinicHours, ClinicHoursTemplate, ClinicSettings, ExportLog, ExportSettings, Holiday


@admin.register(ClinicSettings)
class ClinicSettingsAdmin(admin.ModelAdmin):
    list_display = ("clinic_name", "clinic_phone", "consult_time_minutes", "max_booking_days", "updated_at")


@admin.register(ClinicHoursTemplate)
class ClinicHoursTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "doctor", "is_default", "created_at")
    list_filter = ("is_default", "doctor")


@admin.register(ClinicHours)
class ClinicHoursAdmin(admin.ModelAdmin):
    list_display = ("template", "day_of_week", "shift_label", "start_time", "end_time", "is_active")
    list_filter = ("template", "day_of_week", "is_active")


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "recurring_yearly")
    list_filter = ("recurring_yearly",)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        "patient_name",
        "phone",
        "pincode",
        "schedule_template",
        "appointment_date",
        "appointment_time",
        "consult_units",
        "assigned_to",
        "status",
    )
    list_filter = ("status", "appointment_date", "schedule_template")
    search_fields = ("patient_name", "phone", "address", "pincode")


@admin.register(ExportSettings)
class ExportSettingsAdmin(admin.ModelAdmin):
    list_display = ("auto_export_enabled", "frequency", "export_time", "destination_folder_1", "destination_folder_2")


@admin.register(ExportLog)
class ExportLogAdmin(admin.ModelAdmin):
    list_display = ("filename", "trigger", "success", "created_at")
    list_filter = ("trigger", "success")
