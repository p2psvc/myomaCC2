import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone


class ClinicBranch(models.TextChoices):
    MYOMA = "MyoMa", "MyoMa"
    TRSD = "TRSD", "TRSD"
    SPTT = "SPTT", "SPTT"
    MTA = "MTA", "MTA"
    YZN = "YZN", "YZN"
    TPH = "TPH", "TPH"
    TSP1 = "TSP1", "TSP1"
    TSP2 = "TSP2", "TSP2"
    NOGH = "NOGH", "NOGH"
    TGH = "TGH", "TGH"
    JICA = "JICA", "JICA"
    YGH = "YGH", "YGH"
    ISH = "ISH", "ISH"


def new_patient_number():
    return f"TMP-{uuid.uuid4().hex[:20].upper()}"


def private_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"patient-files/{instance.patient_id}/{uuid.uuid4().hex}.{extension}"


class VitalSigns(models.Model):
    weight_kg = models.DecimalField(
        "Weight (kg)",
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.1), MaxValueValidator(500)],
    )
    height_cm = models.DecimalField(
        "Height (cm)",
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(20), MaxValueValidator(250)],
    )
    systolic_bp = models.PositiveSmallIntegerField(
        "Systolic blood pressure (mmHg)",
        null=True,
        blank=True,
        validators=[MinValueValidator(20), MaxValueValidator(300)],
    )
    diastolic_bp = models.PositiveSmallIntegerField(
        "Diastolic blood pressure (mmHg)",
        null=True,
        blank=True,
        validators=[MinValueValidator(10), MaxValueValidator(200)],
    )
    pulse_rate = models.PositiveSmallIntegerField(
        "Pulse rate (bpm)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(300)],
    )
    temperature_c = models.DecimalField(
        "Temperature (°C)",
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(25), MaxValueValidator(45)],
    )
    respiratory_rate = models.PositiveSmallIntegerField(
        "Respiratory rate (/min)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
    )
    oxygen_saturation = models.DecimalField(
        "Oxygen saturation (%)",
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        systolic = self.systolic_bp
        diastolic = self.diastolic_bp
        if systolic is not None and diastolic is not None and systolic <= diastolic:
            raise ValidationError(
                {"diastolic_bp": "Diastolic pressure must be below systolic pressure."}
            )

    @property
    def bmi(self):
        if self.weight_kg is None or self.height_cm is None or self.height_cm <= 0:
            return None
        return (
            self.weight_kg
            * Decimal("10000")
            / (self.height_cm * self.height_cm)
        ).quantize(Decimal("0.1"))


class StaffProfile(models.Model):
    class Role(models.TextChoices):
        DOCTOR = "doctor", "Doctor"
        CLINIC_STAFF = "clinic_staff", "Clinic staff"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="staff_profile"
    )
    display_name = models.CharField(max_length=160)
    phone = models.CharField(max_length=40, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_name"]

    def __str__(self):
        return self.display_name

    @property
    def login_status(self):
        if not self.active or not self.user.is_active:
            return "Inactive"
        if not self.user.has_usable_password():
            return "Password not set"
        return "Active"


class Patient(VitalSigns):
    class Sex(models.TextChoices):
        FEMALE = "F", "Female"
        MALE = "M", "Male"
        OTHER = "O", "Other"
        UNSPECIFIED = "U", "Prefer not to say"

    patient_number = models.CharField(
        max_length=24, unique=True, default=new_patient_number, editable=False
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    branch = models.CharField(
        max_length=8,
        choices=ClinicBranch.choices,
        default=ClinicBranch.MYOMA,
    )
    date_of_birth = models.DateField(null=True, blank=True)
    father_name = models.CharField(max_length=200, blank=True)
    sex = models.CharField(
        max_length=1, choices=Sex.choices, default=Sex.UNSPECIFIED
    )
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True, null=True)
    address = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    is_demo = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="registered_patients",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_patients",
    )

    class Meta:
        ordering = ["last_name", "first_name", "id"]

    def __str__(self):
        return f"{self.last_name}, {self.first_name} ({self.patient_number})"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if is_new:
            self.patient_number = new_patient_number()
        super().save(*args, **kwargs)
        if is_new:
            year = timezone.localtime(self.created_at).year
            self.patient_number = f"MMC-{year}-{self.pk:06d}"
            type(self).objects.filter(pk=self.pk).update(
                patient_number=self.patient_number
            )

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        if self.date_of_birth > today:
            return None
        return (
            today.year
            - self.date_of_birth.year
            - (
                (today.month, today.day)
                < (self.date_of_birth.month, self.date_of_birth.day)
            )
        )


class Encounter(VitalSigns):
    patient = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name="encounters"
    )
    visit_date = models.DateField(default=timezone.localdate)
    branch = models.CharField(
        max_length=8,
        choices=ClinicBranch.choices,
        default=ClinicBranch.MYOMA,
    )
    clinician = models.ForeignKey(
        StaffProfile, on_delete=models.PROTECT, related_name="encounters"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_encounters",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_encounters",
    )
    complaints = models.TextField(blank=True)
    findings = models.TextField(blank=True)
    assessment = models.TextField(blank=True)
    treatment_changes = models.TextField(blank=True)
    plan = models.TextField(blank=True)
    next_lab_check = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-visit_date", "-id"]

    def __str__(self):
        return f"{self.patient.patient_number} visit on {self.visit_date}"


class RecordAuditEvent(models.Model):
    class Action(models.TextChoices):
        PATIENT_CREATED = "patient_created", "Patient registered"
        PATIENT_UPDATED = "patient_updated", "Patient details updated"
        ENCOUNTER_CREATED = "encounter_created", "Visit recorded"
        ENCOUNTER_UPDATED = "encounter_updated", "Visit updated"

    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="audit_events"
    )
    encounter = models.ForeignKey(
        Encounter,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="patient_record_audit_events",
    )
    action = models.CharField(max_length=24, choices=Action.choices)
    changed_fields = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_action_display()} · {self.patient.patient_number}"


class Medication(models.Model):
    encounter = models.ForeignKey(
        Encounter, on_delete=models.CASCADE, related_name="medications"
    )
    name = models.CharField(max_length=160)
    dose = models.CharField(max_length=100, blank=True)
    route = models.CharField(max_length=80, blank=True)
    frequency = models.CharField(max_length=100, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    instructions = models.CharField(max_length=250, blank=True)

    def __str__(self):
        return self.name


class LabResult(models.Model):
    patient = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name="lab_results"
    )
    collected_at = models.DateField()
    test_name = models.CharField(max_length=160)
    value = models.CharField(max_length=100)
    unit = models.CharField(max_length=60, blank=True)
    reference_range = models.CharField(max_length=100, blank=True)
    source_file = models.ForeignKey(
        "LabAttachment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="results",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-collected_at", "test_name", "id"]
        indexes = [
            models.Index(fields=["patient", "collected_at"]),
            models.Index(fields=["patient", "test_name"]),
        ]

    def __str__(self):
        return f"{self.test_name}: {self.value} {self.unit}".strip()


class LabAttachment(models.Model):
    patient = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name="lab_attachments"
    )
    file = models.FileField(upload_to=private_upload_path)
    original_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]

    def __str__(self):
        return self.original_name
