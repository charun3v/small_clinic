from django import forms

from clinical.models import Visit

from .models import Invoice


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = [
            "patient",
            "visit",
            "consultation_fee",
            "investigation_fee",
            "other_charges",
            "discount",
            "payment_status",
            "payment_mode",
            "notes",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["visit"].required = False
        self.fields["visit"].queryset = Visit.objects.select_related("patient").order_by("-visit_date")[:50]
