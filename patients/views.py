from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from accounts.models import User
from accounts.permissions import require_roles_or_403

from .forms import PatientDocumentForm, PatientForm
from .models import Patient, PatientDocument


@login_required
def patient_list_view(request):
    query = request.GET.get("q", "").strip()
    patients = Patient.objects.all()
    if query:
        digits = "".join(ch for ch in query if ch.isdigit())
        q_filter = (
            Q(full_name__icontains=query)
            | Q(uhid__icontains=query)
            | Q(phone__icontains=query)
            | Q(abha_id__icontains=query)
            | Q(abha_address__icontains=query)
        )
        if digits:
            q_filter |= Q(abha_id__icontains=digits) | Q(phone__icontains=digits)
        patients = patients.filter(q_filter)

    paginator = Paginator(patients, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "patients/patient_list.html",
        {
            "page_title": "Patients",
            "page_obj": page_obj,
            "query": query,
            "total_count": patients.count(),
        },
    )


@login_required
def patient_create_view(request):
    initial = {}
    for key in ("full_name", "age", "phone", "address"):
        val = request.GET.get(key)
        if val:
            initial[key] = val

    if request.method == "POST":
        form = PatientForm(request.POST)
        if form.is_valid():
            patient = form.save(commit=False)
            patient.registered_by = request.user
            patient.save()
            messages.success(request, f"Patient {patient.full_name} registered with ID {patient.uhid}.")
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientForm(initial=initial)

    return render(
        request,
        "patients/patient_form.html",
        {"page_title": "Register Patient", "form": form, "is_new": True},
    )


@login_required
def patient_edit_view(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    if request.method == "POST":
        form = PatientForm(request.POST, instance=patient)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated details for {patient.full_name}.")
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientForm(instance=patient)

    return render(
        request,
        "patients/patient_form.html",
        {"page_title": f"Edit Patient: {patient.full_name}", "form": form, "patient": patient, "is_new": False},
    )


@login_required
def patient_detail_view(request, pk):
    patient = get_object_or_404(Patient, pk=pk)

    if request.user.can_manage_clinical_scans:
        documents = patient.documents.select_related("uploaded_by", "visit").all()
    else:
        documents = patient.documents.filter(
            category__in=PatientDocument.NON_CLINICAL_CATEGORIES
        ).select_related("uploaded_by")

    visits = patient.visits.select_related("attending_doctor").all() if request.user.can_view_clinical else []
    appointments = patient.appointments.select_related("assigned_to").order_by("-appointment_date", "-appointment_time")[:10]
    invoices = patient.invoices.order_by("-created_at")[:10] if request.user.can_view_billing else []

    return render(
        request,
        "patients/patient_detail.html",
        {
            "page_title": f"{patient.full_name} ({patient.uhid})",
            "patient": patient,
            "documents": documents,
            "visits": visits,
            "appointments": appointments,
            "invoices": invoices,
        },
    )


@login_required
def scan_upload_view(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    initial = {}
    visit_id = request.GET.get("visit")
    if visit_id and request.user.can_manage_clinical_scans:
        initial["visit"] = visit_id
    cat = request.GET.get("category")
    if cat in dict(PatientDocument.Category.choices):
        if request.user.can_manage_clinical_scans or cat in PatientDocument.NON_CLINICAL_CATEGORIES:
            initial["category"] = cat

    if request.method == "POST":
        form = PatientDocumentForm(request.POST, request.FILES, patient=patient, user=request.user)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.patient = patient
            doc.uploaded_by = request.user
            doc.save()
            messages.success(request, f"Uploaded scan '{doc.title}' for {patient.full_name}.")
            if doc.visit_id and request.user.can_view_clinical:
                return redirect("visit_detail", pk=doc.visit_id)
            return redirect("patient_detail", pk=patient.pk)
    else:
        form = PatientDocumentForm(patient=patient, user=request.user, initial=initial)

    return render(
        request,
        "patients/scan_upload.html",
        {
            "page_title": f"Scan / Upload Document — {patient.full_name}",
            "patient": patient,
            "form": form,
        },
    )


@login_required
def scan_delete_view(request, pk):
    doc = get_object_or_404(PatientDocument, pk=pk)
    if doc.category not in PatientDocument.NON_CLINICAL_CATEGORIES:
        require_roles_or_403(request.user, User.Role.ADMIN, User.Role.DOCTOR, User.Role.CONSULTANT, User.Role.NURSE)
    if request.method == "POST":
        patient_pk = doc.patient_id
        title = doc.title
        doc.file.delete(save=False)
        doc.delete()
        messages.success(request, f"Deleted scan '{title}'.")
        return redirect("patient_detail", pk=patient_pk)
    return redirect("patient_detail", pk=doc.patient_id)


@login_required
def patient_lookup_api(request):
    pid = request.GET.get("id")
    if not pid:
        return JsonResponse({"found": False})
    patient = Patient.objects.filter(pk=pid).first()
    if not patient:
        return JsonResponse({"found": False})
    return JsonResponse(
        {
            "found": True,
            "id": patient.pk,
            "uhid": patient.uhid,
            "full_name": patient.full_name,
            "age": patient.age,
            "phone": patient.phone,
            "address": patient.address,
            "abha_id": patient.abha_id or "",
        }
    )
