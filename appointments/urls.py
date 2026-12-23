from django.urls import path

from . import views

urlpatterns = [
    path("", views.appointment_list_view, name="appointment_list"),
    path("book/", views.appointment_create_view, name="appointment_create"),
    path("<int:pk>/edit/", views.appointment_edit_view, name="appointment_edit"),
    path("<int:pk>/status/", views.appointment_status_view, name="appointment_status"),
    path("<int:pk>/register-patient/", views.appointment_register_patient_view, name="appointment_register_patient"),
    path("api/hours/", views.clinic_hours_api, name="clinic_hours_api"),
    path("hours/", views.clinic_hours_list_view, name="clinic_hours_list"),
    path("hours/add/", views.clinic_hours_create_view, name="clinic_hours_create"),
    path("hours/<int:pk>/edit/", views.clinic_hours_edit_view, name="clinic_hours_edit"),
    path("hours/<int:pk>/delete/", views.clinic_hours_delete_view, name="clinic_hours_delete"),
    path("holidays/", views.holiday_list_view, name="holiday_list"),
    path("holidays/add/", views.holiday_create_view, name="holiday_create"),
    path("holidays/<int:pk>/edit/", views.holiday_edit_view, name="holiday_edit"),
    path("holidays/<int:pk>/delete/", views.holiday_delete_view, name="holiday_delete"),
]
