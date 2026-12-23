from django.urls import path

from . import views

urlpatterns = [
    path("", views.invoice_list_view, name="invoice_list"),
    path("new/", views.invoice_create_view, name="invoice_create"),
    path("<int:pk>/", views.invoice_detail_view, name="invoice_detail"),
    path("<int:pk>/edit/", views.invoice_edit_view, name="invoice_edit"),
]
