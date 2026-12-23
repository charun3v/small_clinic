from django.contrib import admin

from .models import Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "attending_doctor", "visit_date", "follow_up_date")
    search_fields = ("patient__full_name", "patient__uhid", "impression", "investigation_ordered")
    list_filter = ("attending_doctor", "visit_date")
