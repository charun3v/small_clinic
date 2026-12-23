from django.contrib import admin

from .models import Appointment, ClinicHours, Holiday


@admin.register(ClinicHours)
class ClinicHoursAdmin(admin.ModelAdmin):
    list_display = ("day_of_week", "shift_label", "start_time", "end_time", "is_active")
    list_filter = ("day_of_week", "is_active")


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "recurring_yearly")
    list_filter = ("recurring_yearly",)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("patient_name", "phone", "appointment_date", "appointment_time", "assigned_to", "status")
    list_filter = ("status", "appointment_date")
    search_fields = ("patient_name", "phone", "address")
