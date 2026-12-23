from django.urls import path

from . import views

urlpatterns = [
    path("", views.appointment_list_view, name="appointment_list"),
    path("book/", views.appointment_create_view, name="appointment_create"),
    path("<int:pk>/edit/", views.appointment_edit_view, name="appointment_edit"),
    path("<int:pk>/status/", views.appointment_status_view, name="appointment_status"),
    path("<int:pk>/register-patient/", views.appointment_register_patient_view, name="appointment_register_patient"),
    path("api/hours/", views.clinic_hours_api, name="clinic_hours_api"),
    path("settings/", views.clinic_settings_view, name="clinic_settings"),
    path("hours/", views.clinic_hours_list_view, name="clinic_hours_list"),
    path("hours/templates/add/", views.template_create_view, name="template_create"),
    path("hours/templates/<int:pk>/edit/", views.template_edit_view, name="template_edit"),
    path("hours/templates/<int:pk>/delete/", views.template_delete_view, name="template_delete"),
    path("hours/templates/<int:pk>/quick-apply/", views.template_quick_apply_view, name="template_quick_apply"),
    path("hours/add/", views.clinic_hours_create_view, name="clinic_hours_create"),
    path("hours/<int:pk>/edit/", views.clinic_hours_edit_view, name="clinic_hours_edit"),
    path("hours/<int:pk>/delete/", views.clinic_hours_delete_view, name="clinic_hours_delete"),
    path("holidays/", views.holiday_list_view, name="holiday_list"),
    path("holidays/add/", views.holiday_create_view, name="holiday_create"),
    path("holidays/<int:pk>/edit/", views.holiday_edit_view, name="holiday_edit"),
    path("holidays/<int:pk>/delete/", views.holiday_delete_view, name="holiday_delete"),
    path("export/", views.export_settings_view, name="export_settings"),
    path("export/run/", views.export_manual_run_view, name="export_manual_run"),
    path("export/download/", views.export_download_view, name="export_download"),
    path("import/", views.data_import_view, name="data_import"),
    path("import/template/<str:target>/", views.csv_template_download_view, name="csv_template_download"),
]
