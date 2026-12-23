from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import get_object_or_404, redirect, render

from accounts.models import User
from accounts.permissions import roles_required
from appointments.models import Appointment
from patients.models import Patient

from .forms import ClinicalVisitForm, VitalsForm
from .models import Visit


@roles_required(User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT, User.Role.NURSE)
def visit_list_view(request):
    query = request.GET.get("q", "").strip()
    visits = Visit.objects.select_related("patient", "attending_doctor")
    if query:
        visits = visits.filter(
            Q(patient__full_name__icontains=query)
            | Q(patient__uhid__icontains=query)
            | Q(patient__abha_id__icontains=query)
            | Q(impression__icontains=query)
            | Q(investigation_ordered__icontains=query)
        )
    paginator = Paginator(visits, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "clinical/visit_list.html",
        {"page_title": "Clinical Visits & Notes", "page_obj": page_obj, "query": query},
    )


@roles_required(User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT, User.Role.NURSE, User.Role.CASHIER)
def visit_create_view(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    appointment = None
    appt_id = request.GET.get("appointment")
    if appt_id:
        appointment = Appointment.objects.filter(pk=appt_id).first()

    is_clinician = request.user.can_edit_clinical
    FormClass = ClinicalVisitForm if is_clinician else VitalsForm
    is_logged_in_doctor = request.user.role in (User.Role.DOCTOR, User.Role.CONSULTANT)

    initial = {}
    if is_logged_in_doctor:
        initial["attending_doctor"] = request.user
    elif appointment and appointment.assigned_to_id:
        initial["attending_doctor"] = appointment.assigned_to_id

    # Only prepopulate Height from the patient's most recent entry with a recorded height
    last_height = (
        patient.visits.filter(height_cm__isnull=False)
        .annotate(effective_date=Coalesce("consult_date", TruncDate("visit_date")))
        .order_by("-effective_date", "-visit_date")
        .values_list("height_cm", flat=True)
        .first()
    )
    if last_height is not None:
        initial["height_cm"] = last_height

    if is_clinician and appointment and appointment.reason:
        initial["chief_complaints"] = appointment.reason

    form_kwargs = {"user": request.user} if is_clinician else {}
    if request.method == "POST":
        form = FormClass(request.POST, **form_kwargs)
        if form.is_valid():
            visit = form.save(commit=False)
            visit.patient = patient
            visit.appointment = appointment
            visit.recorded_by = request.user
            if is_logged_in_doctor:
                visit.attending_doctor = request.user
            visit.save()
            if appointment:
                appointment.patient = patient
                appointment.status = (
                    Appointment.Status.COMPLETED if is_clinician else Appointment.Status.CHECKED_IN
                )
                appointment.save(update_fields=["patient", "status", "updated_at"])
            messages.success(
                request,
                f"Saved {'visit record' if is_clinician else 'vitals'} for {patient.full_name}.",
            )
            if request.user.can_view_clinical:
                return redirect("visit_detail", pk=visit.pk)
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = FormClass(initial=initial, **form_kwargs)

    previous_visits = (
        patient.visits.select_related("attending_doctor")
        .annotate(effective_date=Coalesce("consult_date", TruncDate("visit_date")))
        .order_by("-effective_date", "-visit_date")
        if request.user.can_view_clinical
        else []
    )

    return render(
        request,
        "clinical/visit_form.html",
        {
            "page_title": f"New {'Clinical Record' if is_clinician else 'Vitals Entry'} — {patient.full_name}",
            "patient": patient,
            "appointment": appointment,
            "form": form,
            "is_clinician": is_clinician,
            "is_logged_in_doctor": is_logged_in_doctor,
            "is_new": True,
            "previous_visits": previous_visits,
        },
    )


@roles_required(User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT, User.Role.NURSE)
def visit_detail_view(request, pk):
    visit = get_object_or_404(Visit.objects.select_related("patient", "attending_doctor", "recorded_by"), pk=pk)
    scans = visit.scans.all()
    all_patient_scans = visit.patient.documents.all()[:8]
    return render(
        request,
        "clinical/visit_detail.html",
        {
            "page_title": f"Visit #{visit.pk} — {visit.patient.full_name}",
            "visit": visit,
            "patient": visit.patient,
            "scans": scans,
            "all_patient_scans": all_patient_scans,
        },
    )


@roles_required(User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT)
def visit_edit_view(request, pk):
    visit = get_object_or_404(Visit.objects.select_related("patient"), pk=pk)
    is_clinician = True
    is_logged_in_doctor = request.user.role in (User.Role.DOCTOR, User.Role.CONSULTANT)
    form_kwargs = {"user": request.user}

    if request.method == "POST":
        form = ClinicalVisitForm(request.POST, instance=visit, **form_kwargs)
        if form.is_valid():
            updated = form.save(commit=False)
            if is_logged_in_doctor:
                updated.attending_doctor = request.user
            updated.save()
            messages.success(request, f"Updated visit #{visit.pk} for {visit.patient.full_name}.")
            return redirect("visit_detail", pk=visit.pk)
    else:
        form = ClinicalVisitForm(instance=visit, **form_kwargs)

    previous_visits = (
        visit.patient.visits.exclude(pk=visit.pk)
        .select_related("attending_doctor")
        .annotate(effective_date=Coalesce("consult_date", TruncDate("visit_date")))
        .order_by("-effective_date", "-visit_date")
    )

    return render(
        request,
        "clinical/visit_form.html",
        {
            "page_title": f"Edit Clinical Record — Visit #{visit.pk}",
            "visit": visit,
            "patient": visit.patient,
            "form": form,
            "is_clinician": is_clinician,
            "is_logged_in_doctor": is_logged_in_doctor,
            "is_new": False,
            "previous_visits": previous_visits,
        },
    )


@roles_required(User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT, User.Role.NURSE)
def visit_print_view(request, pk):
    visit = get_object_or_404(Visit.objects.select_related("patient", "attending_doctor"), pk=pk)
    return render(
        request,
        "clinical/visit_print.html",
        {"page_title": f"Print Preview — {visit.patient.full_name}", "visit": visit, "patient": visit.patient},
    )
