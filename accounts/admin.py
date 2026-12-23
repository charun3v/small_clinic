from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Clinic Role & Details",
            {"fields": ("role", "phone", "specialization", "qualification", "designation", "registration_number")},
        ),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (
            "Clinic Role & Details",
            {"fields": ("role", "phone", "specialization", "qualification", "designation", "registration_number")},
        ),
    )
    list_display = ("username", "first_name", "last_name", "role", "phone", "is_active")
    list_filter = ("role", "is_active")
