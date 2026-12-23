from django.urls import path

from . import views

urlpatterns = [
    path("", views.visit_list_view, name="visit_list"),
    path("patient/<int:patient_pk>/new/", views.visit_create_view, name="visit_create"),
    path("<int:pk>/", views.visit_detail_view, name="visit_detail"),
    path("<int:pk>/edit/", views.visit_edit_view, name="visit_edit"),
    path("<int:pk>/print/", views.visit_print_view, name="visit_print"),
]
