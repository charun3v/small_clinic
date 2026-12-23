from django import forms

from accounts.models import User

from .models import Visit


class VitalsForm(forms.ModelForm):
    """Used by Nurse (and can be embedded alongside full clinical form)."""

    class Meta:
        model = Visit
        fields = [
            "attending_doctor",
            "blood_pressure",
            "pulse_bpm",
            "temperature_f",
            "spo2_percent",
            "weight_kg",
            "height_cm",
            "chief_complaints",
        ]
        widgets = {
            "blood_pressure": forms.TextInput(attrs={"placeholder": "120/80"}),
            "chief_complaints": forms.Textarea(attrs={"rows": 3, "placeholder": "Presenting complaints / triage notes"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attending_doctor"].queryset = User.objects.filter(
            role__in=[User.Role.DOCTOR, User.Role.CONSULTANT], is_active=True
        )
        self.fields["attending_doctor"].required = False


class ClinicalVisitForm(forms.ModelForm):
    """Full clinical encounter form for Doctor, Consultant, and Admin."""

    class Meta:
        model = Visit
        fields = [
            "attending_doctor",
            "blood_pressure",
            "pulse_bpm",
            "temperature_f",
            "spo2_percent",
            "weight_kg",
            "height_cm",
            "chief_complaints",
            "examination_notes",
            "investigation_ordered",
            "impression",
            "plan",
            "advice",
            "follow_up_plan",
            "follow_up_date",
        ]
        widgets = {
            "blood_pressure": forms.TextInput(attrs={"placeholder": "120/80"}),
            "chief_complaints": forms.Textarea(attrs={"rows": 3, "placeholder": "Symptoms, duration, relevant history..."}),
            "examination_notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Physical examination findings..."}),
            "investigation_ordered": forms.Textarea(attrs={"rows": 3, "placeholder": "e.g. CBC, Fasting Blood Sugar, Chest X-Ray PA view..."}),
            "impression": forms.Textarea(attrs={"rows": 3, "placeholder": "Provisional / final clinical impression..."}),
            "plan": forms.Textarea(attrs={"rows": 4, "placeholder": "Medications, dosage, duration, procedures..."}),
            "advice": forms.Textarea(attrs={"rows": 3, "placeholder": "Diet, rest, warning signs, lifestyle advice..."}),
            "follow_up_plan": forms.Textarea(attrs={"rows": 2, "placeholder": "Review after 7 days with reports..."}),
            "follow_up_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attending_doctor"].queryset = User.objects.filter(
            role__in=[User.Role.DOCTOR, User.Role.CONSULTANT], is_active=True
        )
        self.fields["attending_doctor"].required = False
