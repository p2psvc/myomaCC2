from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms import inlineformset_factory
from django.utils import timezone

from .models import ClinicBranch, Encounter, Medication, Patient, StaffProfile

VITAL_SIGN_FIELDS = (
    "weight_kg",
    "height_cm",
    "systolic_bp",
    "diastolic_bp",
    "pulse_rate",
    "temperature_c",
    "respiratory_rate",
    "oxygen_saturation",
)

VITAL_SIGN_WIDGETS = {
    "weight_kg": forms.NumberInput(attrs={"step": "0.01", "min": "0.1", "max": "500"}),
    "height_cm": forms.NumberInput(attrs={"step": "0.1", "min": "20", "max": "250"}),
    "systolic_bp": forms.NumberInput(attrs={"step": "1", "min": "20", "max": "300"}),
    "diastolic_bp": forms.NumberInput(attrs={"step": "1", "min": "10", "max": "200"}),
    "pulse_rate": forms.NumberInput(attrs={"step": "1", "min": "1", "max": "300"}),
    "temperature_c": forms.NumberInput(attrs={"step": "0.1", "min": "25", "max": "45"}),
    "respiratory_rate": forms.NumberInput(attrs={"step": "1", "min": "1", "max": "100"}),
    "oxygen_saturation": forms.NumberInput(attrs={"step": "0.1", "min": "0", "max": "100"}),
}


class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            "first_name",
            "last_name",
            "branch",
            "date_of_birth",
            "father_name",
            "sex",
            "phone",
            "email",
            "address",
            "emergency_contact",
            "notes",
            *VITAL_SIGN_FIELDS,
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            **VITAL_SIGN_WIDGETS,
        }

    def clean_date_of_birth(self):
        birth_date = self.cleaned_data.get("date_of_birth")
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError("Date of birth cannot be in the future.")
        return birth_date

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].required = False
        self.fields["branch"].initial = ClinicBranch.MYOMA

    def clean_branch(self):
        return self.cleaned_data.get("branch") or ClinicBranch.MYOMA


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
            "branch",
            "clinician",
            *VITAL_SIGN_FIELDS,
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
            **VITAL_SIGN_WIDGETS,
        }

    def __init__(
        self, *args, clinician_locked=False, allow_historical_date=False, **kwargs
    ):
        super().__init__(*args, **kwargs)
        self.fields["branch"].required = False
        self.fields["branch"].initial = ClinicBranch.MYOMA
        self.allow_historical_date = allow_historical_date
        doctors = StaffProfile.objects.filter(
            role=StaffProfile.Role.DOCTOR, active=True
        )
        if self.instance.pk and self.instance.clinician_id:
            doctors = StaffProfile.objects.filter(
                Q(pk__in=doctors.values("pk"))
                | Q(pk=self.instance.clinician_id)
            )
        self.fields["clinician"].queryset = doctors
        if clinician_locked and self.instance.clinician_id:
            self.fields["clinician"].disabled = True

    def clean_branch(self):
        return self.cleaned_data.get("branch") or ClinicBranch.MYOMA

    def clean_visit_date(self):
        visit_date = self.cleaned_data["visit_date"]
        if visit_date < timezone.localdate() and not self.allow_historical_date:
            raise forms.ValidationError(
                "Only a system administrator can record or change a past-dated visit."
            )
        return visit_date


class StaffProfileForm(forms.ModelForm):
    class Meta:
        model = StaffProfile
        fields = ["display_name"]


class DoctorCreateForm(forms.Form):
    username = forms.CharField(max_length=150)
    display_name = forms.CharField(max_length=160)
    phone = forms.CharField(max_length=40, required=False)
    email = forms.EmailField(required=False)
    password1 = forms.CharField(
        label="Initial password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm initial password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    confirm_downgrade = forms.BooleanField(
        required=False,
        label="Confirm removal of administrator access when linking an existing admin account",
    )

    def __init__(self, *args, actor, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data["username"]
        user = get_user_model().objects.filter(username__iexact=username).first()
        self.existing_user = user
        if user and hasattr(user, "staff_profile"):
            raise forms.ValidationError("This username is already in use.")
        if user and user.pk == self.actor.pk:
            raise forms.ValidationError(
                "You cannot convert your own administrator account into a doctor login."
            )
        return user.get_username() if user else username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        existing_user = getattr(self, "existing_user", None)
        if password1 != password2 and (password1 or password2):
            self.add_error("password2", "The passwords do not match.")
        if existing_user and (existing_user.is_staff or existing_user.is_superuser):
            if not cleaned_data.get("confirm_downgrade"):
                self.add_error(
                    "confirm_downgrade",
                    "Confirm that this existing account should lose administrator access.",
                )
        elif not existing_user and (not password1 or not password2):
            self.add_error("password1", "A password is required for a new login.")
        if password1 and cleaned_data.get("username"):
            user = get_user_model()(
                username=cleaned_data["username"],
                email=cleaned_data.get("email", ""),
            )
            try:
                validate_password(password1, user)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data


class DoctorEditForm(forms.Form):
    display_name = forms.CharField(max_length=160)
    phone = forms.CharField(max_length=40, required=False)
    email = forms.EmailField(required=False)
    active = forms.BooleanField(required=False, label="Active doctor")
    new_password1 = forms.CharField(
        label="New password (optional)",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, doctor, **kwargs):
        self.doctor = doctor
        initial = kwargs.pop("initial", {})
        initial.update(
            {
                "display_name": doctor.display_name,
                "phone": doctor.phone,
                "email": doctor.user.email,
                "active": doctor.active and doctor.user.is_active,
            }
        )
        super().__init__(*args, initial=initial, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("new_password1")
        password2 = cleaned_data.get("new_password2")
        if password1 or password2:
            if password1 != password2:
                self.add_error("new_password2", "The passwords do not match.")
            if password1:
                try:
                    validate_password(password1, self.doctor.user)
                except ValidationError as error:
                    self.add_error("new_password1", error)
        return cleaned_data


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
