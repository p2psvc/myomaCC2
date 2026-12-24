from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from .models import Encounter, Medication, Patient, StaffProfile


class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            "first_name",
            "last_name",
            "date_of_birth",
            "father_name",
            "sex",
            "phone",
            "email",
            "address",
            "emergency_contact",
            "notes",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_date_of_birth(self):
        birth_date = self.cleaned_data.get("date_of_birth")
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError("Date of birth cannot be in the future.")
        return birth_date


class EncounterForm(forms.ModelForm):
    clinician = forms.ModelChoiceField(
        queryset=StaffProfile.objects.none(),
        label="Interviewing doctor",
        empty_label="Select a doctor",
    )

    class Meta:
        model = Encounter
        fields = [
            "visit_date",
            "clinician",
            "complaints",
            "findings",
            "assessment",
            "treatment_changes",
            "plan",
            "next_lab_check",
        ]
        widgets = {
            "visit_date": forms.DateInput(attrs={"type": "date"}),
            "next_lab_check": forms.DateInput(attrs={"type": "date"}),
            "complaints": forms.Textarea(attrs={"rows": 2}),
            "findings": forms.Textarea(attrs={"rows": 3}),
            "assessment": forms.Textarea(attrs={"rows": 2}),
            "treatment_changes": forms.Textarea(attrs={"rows": 3}),
            "plan": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["clinician"].queryset = StaffProfile.objects.filter(
            role=StaffProfile.Role.DOCTOR, active=True
        )


class MedicationForm(forms.ModelForm):
    class Meta:
        model = Medication
        fields = [
            "name",
            "dose",
            "route",
            "frequency",
            "duration",
            "instructions",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Medicine"}),
            "dose": forms.TextInput(attrs={"placeholder": "Dose"}),
            "route": forms.TextInput(attrs={"placeholder": "Route"}),
            "frequency": forms.TextInput(attrs={"placeholder": "Frequency"}),
            "duration": forms.TextInput(attrs={"placeholder": "Duration"}),
            "instructions": forms.TextInput(attrs={"placeholder": "Instructions"}),
        }


MedicationFormSet = inlineformset_factory(
    Encounter,
    Medication,
    form=MedicationForm,
    extra=1,
    can_delete=True,
    max_num=20,
    validate_max=True,
)
