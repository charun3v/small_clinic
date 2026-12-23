from django import forms
from django.utils import timezone

from accounts.models import User

from .models import Appointment, ClinicHours, Holiday
from .services import is_time_within_clinic_hours


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = [
            "patient",
            "patient_name",
            "age",
            "phone",
            "address",
            "appointment_date",
            "appointment_time",
            "assigned_to",
            "reason",
            "status",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "appointment_date": forms.DateInput(attrs={"type": "date"}),
            "appointment_time": forms.TimeInput(attrs={"type": "time"}),
            "reason": forms.TextInput(attrs={"placeholder": "e.g. Fever, Follow-up, General Checkup"}),
        }

    def __init__(self, *args, is_new=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["patient"].required = False
        self.fields["patient"].widget.attrs["data-lookup-url"] = "/patients/api/lookup/"
        self.fields["assigned_to"].queryset = User.objects.filter(
            role__in=[User.Role.DOCTOR, User.Role.CONSULTANT],
            is_active=True,
        )
        self.fields["assigned_to"].required = False
        self.fields["assigned_to"].empty_label = "Any available Doctor / Consultant"
        if is_new and not self.initial.get("appointment_date"):
            self.initial["appointment_date"] = timezone.localdate()
        if is_new:
            self.fields["status"].initial = Appointment.Status.BOOKED

    def clean(self):
        cleaned = super().clean()
        appt_date = cleaned.get("appointment_date")
        appt_time = cleaned.get("appointment_time")
        status = cleaned.get("status")
        assigned_to = cleaned.get("assigned_to")

        # Skip schedule validation when cancelling or marking no-show
        if appt_date and appt_time and status not in (Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW):
            ok, err = is_time_within_clinic_hours(appt_date, appt_time)
            if not ok:
                raise forms.ValidationError(err)

            # Prevent exact double-booking for the same doctor & slot
            if assigned_to:
                clash_qs = Appointment.objects.filter(
                    appointment_date=appt_date,
                    appointment_time=appt_time,
                    assigned_to=assigned_to,
                ).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
                if self.instance and self.instance.pk:
                    clash_qs = clash_qs.exclude(pk=self.instance.pk)
                if clash_qs.exists():
                    raise forms.ValidationError(
                        f"{assigned_to.display_name} already has a booking at {appt_time:%H:%M} on {appt_date:%d %b %Y}."
                    )
        return cleaned


class ClinicHoursForm(forms.ModelForm):
    class Meta:
        model = ClinicHours
        fields = ["day_of_week", "shift_label", "start_time", "end_time", "is_active"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "shift_label": forms.TextInput(attrs={"placeholder": "e.g. Morning, Evening (optional)"}),
        }


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ["date", "name", "recurring_yearly", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "name": forms.TextInput(attrs={"placeholder": "e.g. Independence Day, Clinic Maintenance"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }
