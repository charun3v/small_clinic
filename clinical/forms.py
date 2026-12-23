from django import forms
from django.utils import timezone

from accounts.models import User

from .models import Visit


class BaseVisitFormMixin:
    def _configure_doctor_and_date(self, user=None):
        self.lock_doctor = user is not None and user.role in (User.Role.DOCTOR, User.Role.CONSULTANT)
        if self.lock_doctor:
            self.fields.pop("attending_doctor", None)
        else:
            self.fields["attending_doctor"].queryset = User.objects.filter(
                role__in=[User.Role.DOCTOR, User.Role.CONSULTANT], is_active=True
            )
            self.fields["attending_doctor"].required = False

        today_str = timezone.localdate().isoformat()
        self.fields["consult_date"].required = True
        self.fields["consult_date"].widget.attrs["max"] = today_str
        self.fields["consult_date"].widget.attrs["required"] = "required"

    def clean_consult_date(self):
        c_date = self.cleaned_data.get("consult_date")
        if not c_date:
            raise forms.ValidationError("Date of Consult is required.")
        if c_date > timezone.localdate():
            raise forms.ValidationError("Date of Consult cannot be in the future.")
        return c_date


VITAL_WIDGETS = {
    "consult_date": forms.DateInput(attrs={"type": "date"}),
    "blood_pressure": forms.TextInput(
        attrs={"placeholder": "120/80", "maxlength": "7", "class": "vital-input vital-bp"}
    ),
    "pulse_bpm": forms.NumberInput(
        attrs={"placeholder": "72", "min": "0", "max": "9999", "class": "vital-input vital-sm"}
    ),
    "temperature_f": forms.NumberInput(
        attrs={"placeholder": "98.6", "step": "0.1", "min": "0", "max": "999.9", "class": "vital-input vital-sm"}
    ),
    "spo2_percent": forms.NumberInput(
        attrs={"placeholder": "98", "min": "0", "max": "9999", "class": "vital-input vital-sm"}
    ),
    "weight_kg": forms.NumberInput(
        attrs={"placeholder": "70", "step": "0.1", "min": "0", "max": "999.9", "class": "vital-input vital-sm"}
    ),
    "height_cm": forms.NumberInput(
        attrs={"placeholder": "170", "step": "0.1", "min": "0", "max": "999.9", "class": "vital-input vital-sm"}
    ),
}


class VitalsForm(BaseVisitFormMixin, forms.ModelForm):
    """Shown to Front Desk (Cashier) and Nurse — ONLY Date, Doctor & Vitals."""

    class Meta:
        model = Visit
        fields = [
            "consult_date",
            "attending_doctor",
            "blood_pressure",
            "pulse_bpm",
            "temperature_f",
            "spo2_percent",
            "weight_kg",
            "height_cm",
        ]
        widgets = dict(VITAL_WIDGETS)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._configure_doctor_and_date(user=user)


class ClinicalVisitForm(BaseVisitFormMixin, forms.ModelForm):
    """Full clinical encounter form for Doctor, Consultant, and Admin."""

    class Meta:
        model = Visit
        fields = [
            "consult_date",
            "attending_doctor",
            "history",
            "chief_complaints",
            "blood_pressure",
            "pulse_bpm",
            "temperature_f",
            "spo2_percent",
            "weight_kg",
            "height_cm",
            "examination_notes",
            "investigation_ordered",
            "impression",
            "plan",
            "advice",
            "follow_up_plan",
            "follow_up_date",
        ]
        labels = {
            "plan": "Plan/Discussion",
        }
        widgets = {
            **VITAL_WIDGETS,
            "history": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Past medical/surgical history, duration, current medications..."}
            ),
            "chief_complaints": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Symptoms, presenting complaints..."}
            ),
            "examination_notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Physical examination findings..."}),
            "investigation_ordered": forms.Textarea(
                attrs={"rows": 3, "placeholder": "e.g. CBC, Fasting Blood Sugar, Chest X-Ray PA view..."}
            ),
            "impression": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Provisional / final clinical impression..."}
            ),
            "plan": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Medications, dosage, discussion, procedures..."}
            ),
            "advice": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Diet, rest, warning signs, lifestyle advice..."}
            ),
            "follow_up_plan": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Review after 7 days with reports..."}
            ),
            "follow_up_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._configure_doctor_and_date(user=user)
