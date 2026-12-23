from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from appointments.models import Appointment, Holiday
from appointments.services import get_clinic_day_status
from billing.models import Invoice
from clinical.models import Visit
from patients.models import Patient

from .forms import StaffCreateForm, StaffUpdateForm
from .models import User
from .permissions import roles_required


@login_required
def dashboard_view(request):
    today = timezone.localdate()
    day_status = get_clinic_day_status(today)

    today_appointments = Appointment.objects.filter(appointment_date=today).select_related(
        "patient", "assigned_to"
    ).order_by("appointment_time")
    upcoming_holidays = Holiday.objects.filter(date__gte=today).order_by("date")[:5]

    stats = {
        "patients_count": Patient.objects.count(),
        "today_bookings": today_appointments.exclude(status=Appointment.Status.CANCELLED).count(),
        "today_waiting": today_appointments.filter(
            status__in=[Appointment.Status.BOOKED, Appointment.Status.CHECKED_IN]
        ).count(),
        "today_visits": 0,
        "today_collection": 0,
        "pending_invoices": 0,
    }

    recent_visits = []
    if request.user.can_view_clinical:
        stats["today_visits"] = Visit.objects.filter(visit_date__date=today).count()
        recent_visits = Visit.objects.select_related("patient", "attending_doctor").order_by("-visit_date")[:6]

    if request.user.can_view_billing:
        today_paid = Invoice.objects.filter(
            created_at__date=today, payment_status=Invoice.PaymentStatus.PAID
        ).aggregate(total=Sum("total_amount"))["total"]
        stats["today_collection"] = today_paid or 0
        stats["pending_invoices"] = Invoice.objects.filter(
            payment_status=Invoice.PaymentStatus.PENDING
        ).count()

    return render(
        request,
        "dashboard.html",
        {
            "page_title": "Dashboard",
            "today": today,
            "day_status": day_status,
            "today_appointments": today_appointments[:12],
            "upcoming_holidays": upcoming_holidays,
            "recent_visits": recent_visits,
            "stats": stats,
        },
    )


@roles_required(User.Role.ADMIN)
def user_list_view(request):
    role_filter = request.GET.get("role", "").strip()
    users = User.objects.all().order_by("role", "first_name", "username")
    if role_filter in dict(User.Role.choices):
        users = users.filter(role=role_filter)
    return render(
        request,
        "accounts/user_list.html",
        {
            "page_title": "Staff & Roles (RBAC)",
            "users": users,
            "role_choices": User.Role.choices,
            "role_filter": role_filter,
        },
    )


@roles_required(User.Role.ADMIN)
def user_create_view(request):
    if request.method == "POST":
        form = StaffCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"Created user '{user.username}' with role {user.get_role_display()}.")
            return redirect("user_list")
    else:
        form = StaffCreateForm()
    return render(
        request,
        "accounts/user_form.html",
        {"page_title": "Add Staff User", "form": form, "is_new": True},
    )


@roles_required(User.Role.ADMIN)
def user_edit_view(request, pk):
    staff_user = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        form = StaffUpdateForm(request.POST, instance=staff_user)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated user '{staff_user.username}'.")
            return redirect("user_list")
    else:
        form = StaffUpdateForm(instance=staff_user)
    return render(
        request,
        "accounts/user_form.html",
        {"page_title": f"Edit Staff: {staff_user.username}", "form": form, "staff_user": staff_user, "is_new": False},
    )
