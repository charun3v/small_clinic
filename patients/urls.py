from django.urls import path

from . import views

urlpatterns = [
    path("", views.patient_list_view, name="patient_list"),
    path("register/", views.patient_create_view, name="patient_create"),
    path("<int:pk>/", views.patient_detail_view, name="patient_detail"),
    path("<int:pk>/edit/", views.patient_edit_view, name="patient_edit"),
    path("<int:pk>/scan/", views.scan_upload_view, name="scan_upload"),
    path("scans/<int:pk>/delete/", views.scan_delete_view, name="scan_delete"),
    path("api/lookup/", views.patient_lookup_api, name="patient_lookup_api"),
]
