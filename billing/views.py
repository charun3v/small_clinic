from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import User
from accounts.permissions import roles_required
from clinical.models import Visit
from patients.models import Patient

from .forms import InvoiceForm
from .models import Invoice


@roles_required(User.Role.ADMIN, User.Role.CASHIER, User.Role.DOCTOR, User.Role.CONSULTANT)
def invoice_list_view(request):
    status_filter = request.GET.get("status", "").strip()
    invoices = Invoice.objects.select_related("patient", "created_by")
    if status_filter in dict(Invoice.PaymentStatus.choices):
        invoices = invoices.filter(payment_status=status_filter)

    today = timezone.localdate()
    today_total = (
        Invoice.objects.filter(created_at__date=today, payment_status=Invoice.PaymentStatus.PAID).aggregate(
            total=Sum("total_amount")
        )["total"]
        or 0
    )
    pending_total = (
        Invoice.objects.filter(payment_status=Invoice.PaymentStatus.PENDING).aggregate(total=Sum("total_amount"))[
            "total"
        ]
        or 0
    )

    paginator = Paginator(invoices, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "billing/invoice_list.html",
        {
            "page_title": "Billing & Receipts",
            "page_obj": page_obj,
            "status_filter": status_filter,
            "status_choices": Invoice.PaymentStatus.choices,
            "today_total": today_total,
            "pending_total": pending_total,
        },
    )


@roles_required(User.Role.ADMIN, User.Role.CASHIER)
def invoice_create_view(request):
    initial = {}
    patient_id = request.GET.get("patient")
    visit_id = request.GET.get("visit")
    if patient_id and Patient.objects.filter(pk=patient_id).exists():
        initial["patient"] = patient_id
    if visit_id:
        v = Visit.objects.filter(pk=visit_id).first()
        if v:
            initial["visit"] = v.pk
            initial["patient"] = v.patient_id

    if request.method == "POST":
        form = InvoiceForm(request.POST)
        if form.is_valid():
            inv = form.save(commit=False)
            inv.created_by = request.user
            inv.save()
            messages.success(request, f"Created receipt {inv.invoice_number} for ₹{inv.total_amount}.")
            return redirect("invoice_detail", pk=inv.pk)
    else:
        form = InvoiceForm(initial=initial)

    return render(
        request,
        "billing/invoice_form.html",
        {"page_title": "New Bill / Receipt", "form": form, "is_new": True},
    )


@roles_required(User.Role.ADMIN, User.Role.CASHIER, User.Role.DOCTOR, User.Role.CONSULTANT)
def invoice_detail_view(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related("patient", "created_by", "visit"), pk=pk)
    return render(
        request,
        "billing/invoice_detail.html",
        {"page_title": f"Receipt {invoice.invoice_number}", "invoice": invoice},
    )


@roles_required(User.Role.ADMIN, User.Role.CASHIER)
def invoice_edit_view(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        form = InvoiceForm(request.POST, instance=invoice)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated invoice {invoice.invoice_number}.")
            return redirect("invoice_detail", pk=invoice.pk)
    else:
        form = InvoiceForm(instance=invoice)

    return render(
        request,
        "billing/invoice_form.html",
        {"page_title": f"Edit Invoice {invoice.invoice_number}", "form": form, "invoice": invoice, "is_new": False},
    )
