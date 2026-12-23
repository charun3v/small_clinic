from django import forms

from clinical.models import Visit

from .models import Patient, PatientDocument, normalize_abha_id


class PatientForm(forms.ModelForm):
    abha_id = forms.CharField(
        required=False,
        label="ABHA Number (14 digits)",
        widget=forms.TextInput(
            attrs={
                "placeholder": "91-1234-5678-9012",
                "data-abha-format": "true",
                "maxlength": "17",
                "class": "input-abha",
            }
        ),
        help_text="Enter 14-digit Ayushman Bharat Health Account number (auto-formatted).",
    )

    class Meta:
        model = Patient
        fields = [
            "full_name",
            "age",
            "date_of_birth",
            "gender",
            "phone",
            "address",
            "abha_id",
            "abha_address",
            "abha_verified",
            "blood_group",
            "allergies",
            "emergency_contact",
            "emergency_contact_phone",
        ]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "input-name", "placeholder": "Full name"}),
            "age": forms.NumberInput(attrs={"min": 0, "max": 9999, "class": "input-age", "placeholder": "Age"}),
            "date_of_birth": forms.DateInput(attrs={"type": "date", "class": "input-date"}),
            "gender": forms.Select(attrs={"class": "input-gender"}),
            "phone": forms.TextInput(attrs={"maxlength": "12", "class": "input-phone", "placeholder": "Phone number"}),
            "address": forms.Textarea(attrs={"rows": 2, "placeholder": "Address"}),
            "allergies": forms.Textarea(
                attrs={"rows": 2, "placeholder": "e.g. Penicillin, Sulfa drugs (leave blank if none)"}
            ),
            "abha_address": forms.TextInput(attrs={"placeholder": "name@abdm", "class": "input-abha-addr"}),
            "blood_group": forms.TextInput(attrs={"maxlength": "10", "class": "input-blood", "placeholder": "e.g. O+"}),
            "emergency_contact": forms.TextInput(attrs={"class": "input-emg-name", "placeholder": "Contact name"}),
            "emergency_contact_phone": forms.TextInput(
                attrs={"maxlength": "12", "class": "input-phone", "placeholder": "Phone number"}
            ),
        }

    def clean_abha_id(self):
        raw = self.cleaned_data.get("abha_id", "").strip()
        if not raw:
            return None
        formatted = normalize_abha_id(raw)
        qs = Patient.objects.filter(abha_id=formatted)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A patient with this ABHA ID is already registered.")
        return formatted


class PatientDocumentForm(forms.ModelForm):
    class Meta:
        model = PatientDocument
        fields = ["category", "title", "visit", "file", "notes"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Blood Sugar Report, Chest X-Ray, ABHA Card"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional observations or lab name"}),
            "file": forms.FileInput(
                attrs={
                    "accept": "image/*,application/pdf",
                    "capture": "environment",
                    "data-preview-target": "scanPreview",
                }
            ),
        }

    def __init__(self, *args, patient=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if patient is not None:
            self.fields["visit"].queryset = Visit.objects.filter(patient=patient).order_by("-visit_date")
        else:
            self.fields["visit"].queryset = Visit.objects.none()
        self.fields["visit"].required = False

        # Restrict categories for Cashier (non-clinical scans only)
        if user is not None and not user.can_manage_clinical_scans:
            self.fields["category"].choices = [
                c for c in PatientDocument.Category.choices if c[0] in PatientDocument.NON_CLINICAL_CATEGORIES
            ]
            self.fields["category"].initial = PatientDocument.Category.ABHA_CARD
            self.fields.pop("visit", None)
