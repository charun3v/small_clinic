from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class StaffCreateForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, required=True, label="First Name")
    last_name = forms.CharField(max_length=150, required=False, label="Last Name")
    email = forms.EmailField(required=False)

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
            "phone",
            "specialization",
            "registration_number",
            "is_active",
        ]


class StaffUpdateForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150, required=True, label="First Name")
    last_name = forms.CharField(max_length=150, required=False, label="Last Name")
    email = forms.EmailField(required=False)
    new_password = forms.CharField(
        required=False,
        widget=forms.PasswordInput,
        label="Reset Password",
        help_text="Leave blank to keep the existing password.",
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "role",
            "phone",
            "specialization",
            "registration_number",
            "is_active",
        ]

    def save(self, commit=True):
        user = super().save(commit=False)
        pw = self.cleaned_data.get("new_password")
        if pw:
            user.set_password(pw)
        if commit:
            user.save()
        return user
