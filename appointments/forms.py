from datetime import timedelta

from django import forms
from django.utils import timezone

from accounts.models import User

from .models import Appointment, ClinicHours, ClinicHoursTemplate, ClinicSettings, ExportSettings, Holiday
from .services import (
    _time_to_minutes,
    get_consult_time_minutes,
    get_max_booking_days,
    is_time_within_clinic_hours,
)


class ClinicSettingsForm(forms.ModelForm):
    class Meta:
        model = ClinicSettings
        fields = [
            "clinic_name",
            "clinic_subtitle",
            "clinic_address",
            "clinic_phone",
            "consult_time_minutes",
            "max_booking_days",
        ]
        widgets = {
            "clinic_address": forms.Textarea(attrs={"rows": 2}),
            "consult_time_minutes": forms.NumberInput(attrs={"min": 5, "max": 120, "step": 5, "style": "width:96px;"}),
            "max_booking_days": forms.NumberInput(attrs={"min": 1, "max": 180, "step": 1, "style": "width:96px;"}),
        }


class ClinicHoursTemplateForm(forms.ModelForm):
    class Meta:
        model = ClinicHoursTemplate
        fields = ["name", "doctor", "description", "is_default"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. UB Evening, Morning OPD"}),
            "description": forms.TextInput(attrs={"placeholder": "Optional notes"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = User.objects.filter(
            role__in=[User.Role.DOCTOR, User.Role.CONSULTANT], is_active=True
        )
        self.fields["doctor"].required = False
        self.fields["doctor"].empty_label = "Clinic-wide (Any Doctor)"


class QuickApplyShiftForm(forms.Form):
    """Apply a single From–To shift to multiple selected days in one step."""

    days = forms.MultipleChoiceField(
        choices=ClinicHours.DayOfWeek.choices,
        widget=forms.CheckboxSelectMultiple,
        label="Days of Week",
    )
    shift_label = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Evening, Morning (optional)"}),
    )
    start_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}), label="From Time")
    end_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}), label="To Time")
    is_active = forms.BooleanField(initial=True, required=False, label="Open")

    def clean(self):
        cleaned = super().clean()
        s = cleaned.get("start_time")
        e = cleaned.get("end_time")
        if s and e and s >= e:
            raise forms.ValidationError("End time ('To') must be later than start time ('From').")
        return cleaned


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = [
            "patient",
            "patient_name",
            "age",
            "phone",
            "address",
            "pincode",
            "reason",
            "schedule_template",
            "appointment_date",
            "appointment_time",
            "consult_units",
            "assigned_to",
            "status",
        ]
        widgets = {
            "patient_name": forms.TextInput(attrs={"placeholder": "Patient name"}),
            "age": forms.NumberInput(
                attrs={"min": 0, "max": 9999, "maxlength": "4", "class": "input-age", "placeholder": "Age"}
            ),
            "phone": forms.TextInput(
                attrs={"maxlength": "12", "class": "input-phone", "placeholder": "Phone number"}
            ),
            "address": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional address"}),
            "pincode": forms.TextInput(
                attrs={"maxlength": "8", "class": "input-pincode", "placeholder": "Pincode"}
            ),
            "appointment_date": forms.DateInput(attrs={"type": "date"}),
            "appointment_time": forms.TimeInput(attrs={"type": "time"}),
            "consult_units": forms.NumberInput(
                attrs={"min": 1, "max": 24, "step": 1, "class": "input-consult-units"}
            ),
            "reason": forms.TextInput(attrs={"placeholder": "Optional (e.g. Fever, Follow-up)"}),
        }

    def __init__(self, *args, is_new=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.consult_minutes = get_consult_time_minutes()
        self.max_booking_days = get_max_booking_days()
        max_date = timezone.localdate() + timedelta(days=self.max_booking_days - 1)
        self.fields["appointment_date"].widget.attrs["max"] = max_date.isoformat()
        self.fields["patient"].required = False
        self.fields["patient"].widget.attrs["data-lookup-url"] = "/patients/api/lookup/"

        self.fields["schedule_template"].queryset = ClinicHoursTemplate.objects.select_related("doctor").all()
        self.fields["schedule_template"].required = False
        self.fields["schedule_template"].empty_label = "Default / All Active Hours"

        self.fields["patient_name"].required = True
        self.fields["age"].required = True
        self.fields["phone"].required = True
        self.fields["address"].required = False
        self.fields["pincode"].required = False
        self.fields["reason"].required = False

        self.fields["assigned_to"].queryset = User.objects.filter(
            role__in=[User.Role.DOCTOR, User.Role.CONSULTANT],
            is_active=True,
        )
        self.fields["assigned_to"].required = False
        self.fields["assigned_to"].empty_label = "Any available Doctor"
        if is_new and not self.initial.get("appointment_date"):
            self.initial["appointment_date"] = timezone.localdate()
        if is_new:
            self.fields["status"].initial = Appointment.Status.BOOKED
            self.fields["consult_units"].initial = 1

    def clean_phone(self):
        val = (self.cleaned_data.get("phone") or "").strip()
        if len(val) > 12:
            raise forms.ValidationError("Phone number can be at most 12 digits/characters.")
        return val

    def clean_pincode(self):
        val = (self.cleaned_data.get("pincode") or "").strip()
        if len(val) > 8:
            raise forms.ValidationError("Pincode can be at most 8 digits/characters.")
        return val

    def clean_age(self):
        val = self.cleaned_data.get("age")
        if val is not None and val > 9999:
            raise forms.ValidationError("Age can be at most 4 digits.")
        return val

    def clean(self):
        cleaned = super().clean()
        appt_date = cleaned.get("appointment_date")
        appt_time = cleaned.get("appointment_time")
        status = cleaned.get("status")
        assigned_to = cleaned.get("assigned_to")
        template = cleaned.get("schedule_template")
        consult_units = cleaned.get("consult_units") or 1

        if appt_date and appt_time and status not in (Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW):
            max_allowed = timezone.localdate() + timedelta(days=self.max_booking_days - 1)
            if appt_date > max_allowed:
                raise forms.ValidationError(
                    f"Bookings can only be made up to {self.max_booking_days} days from today (until {max_allowed:%d-%b-%Y})."
                )
            ok, err = is_time_within_clinic_hours(
                appt_date, appt_time, consult_units=consult_units, template=template
            )
            if not ok:
                raise forms.ValidationError(err)

            new_start = _time_to_minutes(appt_time)
            new_end = new_start + consult_units * self.consult_minutes
            existing_qs = Appointment.objects.filter(appointment_date=appt_date).exclude(
                status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]
            )
            if self.instance and self.instance.pk:
                existing_qs = existing_qs.exclude(pk=self.instance.pk)
            if assigned_to:
                existing_qs = existing_qs.filter(assigned_to=assigned_to)
            elif template and template.doctor_id:
                existing_qs = existing_qs.filter(assigned_to_id=template.doctor_id)

            for ex in existing_qs:
                ex_start = _time_to_minutes(ex.appointment_time)
                ex_end = ex_start + max(1, ex.consult_units) * self.consult_minutes
                if new_start < ex_end and ex_start < new_end:
                    raise forms.ValidationError(
                        f"Slot overlaps with {ex.patient_name}'s booking at {ex.appointment_time:%H:%M} "
                        f"({ex.consult_units} consult unit(s))."
                    )
        return cleaned


class ClinicHoursForm(forms.ModelForm):
    class Meta:
        model = ClinicHours
        fields = ["template", "day_of_week", "shift_label", "start_time", "end_time", "is_active"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "shift_label": forms.TextInput(attrs={"placeholder": "e.g. Morning, Evening (optional)"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["template"].queryset = ClinicHoursTemplate.objects.all()
        self.fields["template"].required = False
        self.fields["template"].empty_label = "No template"


class ExportSettingsForm(forms.ModelForm):
    class Meta:
        model = ExportSettings
        fields = [
            "auto_export_enabled",
            "frequency",
            "weekly_day",
            "monthly_day",
            "export_time",
            "destination_folder_1",
            "destination_folder_2",
        ]
        widgets = {
            "export_time": forms.TimeInput(attrs={"type": "time", "style": "width:120px;"}),
            "monthly_day": forms.NumberInput(attrs={"min": 1, "max": 28, "style": "width:80px;"}),
            "destination_folder_1": forms.TextInput(attrs={"placeholder": r"D:\ClinicBackups\Primary"}),
            "destination_folder_2": forms.TextInput(attrs={"placeholder": r"E:\ClinicBackups\Secondary"}),
        }


class DataImportForm(forms.Form):
    TARGET_CHOICES = [
        ("auto", "Auto-detect (Recommended)"),
        ("patients", "Patients"),
        ("appointments", "Appointments / Bookings"),
        ("visits", "Clinical Visits"),
        ("invoices", "Invoices / Billing"),
        ("holidays", "Holidays"),
    ]
    target = forms.ChoiceField(choices=TARGET_CHOICES, initial="auto", label="Data Type")
    file = forms.FileField(
        label="Select File (.xlsx, .csv, or .zip)",
        widget=forms.FileInput(attrs={"accept": ".xlsx,.csv,.zip"}),
    )


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ["date", "name", "recurring_yearly", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "name": forms.TextInput(attrs={"placeholder": "e.g. Independence Day, Clinic Maintenance"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
