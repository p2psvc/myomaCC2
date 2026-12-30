import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST
from openpyxl import Workbook

from .forms import (
    DoctorCreateForm,
    DoctorEditForm,
    EncounterForm,
    MedicationFormSet,
    PatientForm,
    StaffProfileForm,
    VITAL_SIGN_FIELDS,
)
from .lab_import import LabImportError, parse_lab_file
from .models import (
    Encounter,
    LabAttachment,
    LabResult,
    Patient,
    RecordAuditEvent,
    StaffProfile,
)

ALLOWED_UPLOADS = {".csv", ".xlsx", ".jpg", ".jpeg", ".png", ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
PATIENTS_PER_PAGE = 50
PATIENTS_PER_PAGE_OPTIONS = (25, 50)
PAGE_LINK_WINDOW = 20


@login_required
def dashboard(request):
    patients = Patient.objects.all()
    return render(
        request,
        "records/dashboard.html",
        {
            "patient_count": patients.count(),
            "upcoming_checks": Encounter.objects.select_related("patient")
            .filter(next_lab_check__gte=date.today())
            .order_by("next_lab_check")[:8],
            "recent_patients": patients[:8],
        },
    )


@login_required
def patient_list(request):
    query = request.GET.get("q", "").strip()
    patients = Patient.objects.all()
    if query:
        terms = query.split()
        for term in terms:
            patients = patients.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
            )
    try:
        per_page = int(request.GET.get("per_page", PATIENTS_PER_PAGE))
    except (TypeError, ValueError):
        per_page = PATIENTS_PER_PAGE
    if per_page not in PATIENTS_PER_PAGE_OPTIONS:
        per_page = PATIENTS_PER_PAGE

    page = Paginator(patients, per_page).get_page(request.GET.get("page"))
    page_group_start = ((page.number - 1) // PAGE_LINK_WINDOW) * PAGE_LINK_WINDOW + 1
    page_group_end = min(
        page_group_start + PAGE_LINK_WINDOW - 1, page.paginator.num_pages
    )
    return render(
        request,
        "records/patient_list.html",
        {
            "page": page,
            "patients": page.object_list,
            "query": query,
            "per_page": per_page,
            "per_page_options": PATIENTS_PER_PAGE_OPTIONS,
            "page_numbers": range(page_group_start, page_group_end + 1),
            "previous_page_group": (
                page_group_start - PAGE_LINK_WINDOW
                if page_group_start > 1
                else None
            ),
            "next_page_group": (
                page_group_end + 1
                if page_group_end < page.paginator.num_pages
                else None
            ),
        },
    )


@login_required
def patient_create(request):
    form = PatientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            patient = form.save(commit=False)
            patient.created_by = request.user
            patient.updated_by = request.user
            patient.save()
            RecordAuditEvent.objects.create(
                patient=patient,
                actor=request.user,
                action=RecordAuditEvent.Action.PATIENT_CREATED,
                changed_fields=form.changed_data,
            )
        messages.success(request, "Patient registered.")
        return redirect("patient_detail", pk=patient.pk)
    return render(
        request,
        "records/patient_form.html",
        {
            "form": form,
            "heading": "Register patient",
            "vital_sign_fields": VITAL_SIGN_FIELDS,
        },
    )


@login_required
def patient_edit(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    form = PatientForm(request.POST or None, instance=patient)
    if request.method == "POST" and form.is_valid():
        changed_fields = form.changed_data
        with transaction.atomic():
            patient = form.save(commit=False)
            patient.updated_by = request.user
            patient.save()
            if changed_fields:
                RecordAuditEvent.objects.create(
                    patient=patient,
                    actor=request.user,
                    action=RecordAuditEvent.Action.PATIENT_UPDATED,
                    changed_fields=changed_fields,
                )
        messages.success(request, "Patient details updated.")
        return redirect("patient_detail", pk=patient.pk)
    return render(
        request,
        "records/patient_form.html",
        {
            "form": form,
            "heading": "Edit patient",
            "patient": patient,
            "vital_sign_fields": VITAL_SIGN_FIELDS,
        },
    )


@login_required
def patient_detail(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    return render(
        request,
        "records/patient_detail.html",
        {
            "patient": patient,
            "encounters": patient.encounters.select_related(
                "clinician", "created_by", "updated_by"
            )
            .prefetch_related("medications")
            .all(),
            "attachments": patient.lab_attachments.all(),
            "recent_labs": patient.lab_results.all()[:8],
            "audit_events": patient.audit_events.select_related("actor").all()[:30],
            "today": timezone.localdate(),
            "can_edit_past_visits": request.user.is_superuser,
        },
    )


@login_required
def doctor_list(request):
    is_admin = request.user.is_staff
    doctors = StaffProfile.objects.filter(role=StaffProfile.Role.DOCTOR)
    unlinked_users = None
    if is_admin:
        unlinked_users = (
            get_user_model()
            .objects.filter(staff_profile__isnull=True)
            .exclude(username="demo_seed_recorder")
            .order_by("username")
        )
    return render(
        request,
        "records/doctor_list.html",
        {
            "doctors": doctors.select_related("user"),
            "is_admin": is_admin,
            "unlinked_users": unlinked_users,
        },
    )


@login_required
def doctor_create(request):
    if not request.user.is_staff:
        raise PermissionDenied
    form = DoctorCreateForm(
        request.POST or None,
        actor=request.user,
        initial={"username": request.GET.get("username", "")},
    )
    if request.method == "POST" and form.is_valid():
        User = get_user_model()
        with transaction.atomic():
            existing_user = form.existing_user
            if existing_user:
                user = existing_user
                user.email = form.cleaned_data["email"]
                user.is_active = True
                user.is_staff = False
                user.is_superuser = False
                update_fields = ["email", "is_active", "is_staff", "is_superuser"]
                if form.cleaned_data["password1"]:
                    user.set_password(form.cleaned_data["password1"])
                    update_fields.append("password")
                user.save(update_fields=update_fields)
            else:
                user = User.objects.create_user(
                    username=form.cleaned_data["username"],
                    email=form.cleaned_data["email"],
                    password=form.cleaned_data["password1"],
                )
            doctor = StaffProfile.objects.create(
                user=user,
                display_name=form.cleaned_data["display_name"],
                phone=form.cleaned_data["phone"],
                role=StaffProfile.Role.DOCTOR,
                active=True,
            )
        account_action = (
            "existing login linked and administrator access removed"
            if existing_user
            else "new login created"
        )
        messages.success(
            request,
            f"Doctor {doctor.display_name} was registered; "
            f"{account_action} for '{user.get_username()}'. "
            "The password is not shown again.",
        )
        return redirect("doctor_list")
    return render(
        request,
        "records/doctor_form.html",
        {"form": form, "heading": "Register doctor", "is_new": True},
    )


@login_required
def doctor_edit(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied
    doctor = get_object_or_404(
        StaffProfile, pk=pk, role=StaffProfile.Role.DOCTOR
    )
    form = DoctorEditForm(request.POST or None, doctor=doctor)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            doctor.display_name = form.cleaned_data["display_name"]
            doctor.phone = form.cleaned_data["phone"]
            doctor.active = form.cleaned_data["active"]
            doctor.save(
                update_fields=["display_name", "phone", "active", "updated_at"]
            )
            user = doctor.user
            user.email = form.cleaned_data["email"]
            user.is_active = doctor.active
            fields = ["email", "is_active"]
            if form.cleaned_data["new_password1"]:
                user.set_password(form.cleaned_data["new_password1"])
                fields.append("password")
            user.save(update_fields=fields)
        messages.success(request, f"Doctor {doctor.display_name} was updated.")
        return redirect("doctor_list")
    return render(
        request,
        "records/doctor_form.html",
        {
            "form": form,
            "heading": f"Edit doctor: {doctor.display_name}",
            "doctor": doctor,
            "is_new": False,
        },
    )


@login_required
def account_profile(request):
    profile = get_object_or_404(StaffProfile, user=request.user)
    form = StaffProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your staff display name was updated.")
        return redirect("account_profile")
    return render(request, "records/account_profile.html", {"form": form})


def _encounter_form(request, patient, encounter=None):
    staff_profile = getattr(request.user, "staff_profile", None)
    is_system_admin = request.user.is_superuser
    can_manage_encounter = is_system_admin and encounter is not None
    if (
        (staff_profile is None or not staff_profile.active)
        and not can_manage_encounter
    ):
        messages.error(
            request,
            "An active clinic staff profile is required to record or edit visits.",
        )
        return redirect("patient_detail", pk=patient.pk)

    instance = encounter or Encounter(patient=patient)
    doctor_is_author = (
        staff_profile is not None
        and staff_profile.role == StaffProfile.Role.DOCTOR
    )
    if encounter is not None:
        default_clinician = encounter.clinician
        clinician_locked = True
    elif doctor_is_author:
        default_clinician = staff_profile
        clinician_locked = True
    else:
        default_clinician = None
        clinician_locked = False

    if default_clinician:
        instance.clinician = default_clinician
    initial = {"branch": patient.branch} if patient.branch else {}
    if default_clinician:
        initial["clinician"] = default_clinician.pk
    form = EncounterForm(
        request.POST or None,
        instance=instance,
        clinician_locked=clinician_locked,
        allow_historical_date=is_system_admin,
        initial=initial,
    )
    if encounter is not None and not encounter.branch and patient.branch:
        form.initial["branch"] = patient.branch
    preview_time = timezone.localtime()
    medication_forms = MedicationFormSet(
        request.POST or None, instance=instance, prefix="medications"
    )
    if request.method == "POST" and form.is_valid() and medication_forms.is_valid():
        with transaction.atomic():
            is_new = instance.pk is None
            changed_fields = list(form.changed_data)
            if medication_forms.has_changed():
                changed_fields.append("medicines")
            saved_encounter = form.save(commit=False)
            saved_encounter.patient = patient
            saved_encounter.updated_by = request.user
            if is_new:
                saved_encounter.created_by = request.user
            if clinician_locked:
                saved_encounter.clinician = default_clinician
            saved_encounter.save()
            medication_forms.instance = saved_encounter
            medication_forms.save()
            if is_new or changed_fields:
                RecordAuditEvent.objects.create(
                    patient=patient,
                    encounter=saved_encounter,
                    actor=request.user,
                    action=(
                        RecordAuditEvent.Action.ENCOUNTER_CREATED
                        if is_new
                        else RecordAuditEvent.Action.ENCOUNTER_UPDATED
                    ),
                    changed_fields=changed_fields,
                )
        messages.success(request, "Visit history saved.")
        return redirect("patient_detail", pk=patient.pk)
    return render(
        request,
        "records/encounter_form.html",
        {
            "patient": patient,
            "form": form,
            "medication_forms": medication_forms,
            "heading": "Record visit" if encounter is None else "Edit visit",
            "recording_profile": default_clinician,
            "recording_time": preview_time,
            "clinician_locked": clinician_locked,
            "vital_sign_fields": VITAL_SIGN_FIELDS,
        },
    )


@login_required
def encounter_create(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    return _encounter_form(request, patient)


@login_required
def encounter_edit(request, patient_pk, pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    encounter = get_object_or_404(Encounter, pk=pk, patient=patient)
    if encounter.visit_date < timezone.localdate() and not request.user.is_superuser:
        raise PermissionDenied(
            "Only a system administrator can edit a past-dated visit."
        )
    return _encounter_form(request, patient, encounter)


@login_required
def encounter_print(request, patient_pk, pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    encounter = get_object_or_404(
        Encounter.objects.prefetch_related("medications"),
        pk=pk,
        patient=patient,
    )
    return render(
        request,
        "records/encounter_print.html",
        {"patient": patient, "visit": encounter},
    )


def _lab_matrix(patient):
    results = patient.lab_results.all()
    dates = sorted(set(results.values_list("collected_at", flat=True)), reverse=True)
    tests = defaultdict(dict)
    units = {}
    references = {}
    for result in results:
        tests[result.test_name][result.collected_at] = result.value
        units.setdefault(result.test_name, result.unit)
        references.setdefault(result.test_name, result.reference_range)
    return dates, [
        {
            "name": name,
            "unit": units[name],
            "reference_range": references[name],
            "values": [tests[name].get(lab_date, "") for lab_date in dates],
        }
        for name in sorted(tests, key=str.casefold)
    ]


def _spreadsheet_safe_value(value):
    if not isinstance(value, str):
        return value
    trimmed = value.lstrip()
    if not trimmed or trimmed[0] not in {"=", "+", "-", "@"}:
        return value
    try:
        Decimal(trimmed)
    except InvalidOperation:
        return "'" + value
    return value


@login_required
def lab_comparison(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    dates, rows = _lab_matrix(patient)
    return render(
        request,
        "records/lab_comparison.html",
        {"patient": patient, "dates": dates, "rows": rows},
    )


@login_required
def lab_export(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    dates, rows = _lab_matrix(patient)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="{patient.patient_number}-lab-comparison.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Test", "Unit", "Reference range", *dates])
    for row in rows:
        writer.writerow(
            [
                _spreadsheet_safe_value(value)
                for value in [
                    row["name"],
                    row["unit"],
                    row["reference_range"],
                    *row["values"],
                ]
            ]
        )
    return response


@login_required
def lab_export_xlsx(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    dates, rows = _lab_matrix(patient)
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet(title="Lab comparison")
    sheet.append(["Test", "Unit", "Reference range", *dates])
    for row in rows:
        sheet.append(
            [
                _spreadsheet_safe_value(value)
                for value in [
                    row["name"],
                    row["unit"],
                    row["reference_range"],
                    *row["values"],
                ]
            ]
        )
    content = io.BytesIO()
    workbook.save(content)
    response = HttpResponse(
        content.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{patient.patient_number}-lab-comparison.xlsx"'
    )
    return response


@login_required
@require_POST
def lab_upload(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    uploaded = request.FILES.get("file")
    if uploaded is None:
        messages.error(request, "Choose a lab image or spreadsheet to upload.")
        return redirect("lab_comparison", pk=patient.pk)
    extension = Path(uploaded.name).suffix.lower()
    if extension not in ALLOWED_UPLOADS:
        messages.error(request, "Unsupported file type.")
        return redirect("lab_comparison", pk=patient.pk)
    if uploaded.size > MAX_UPLOAD_BYTES:
        messages.error(request, "Files must be 10 MB or smaller.")
        return redirect("lab_comparison", pk=patient.pk)

    parsed_results = []
    if extension in {".csv", ".xlsx"}:
        try:
            parsed_results = parse_lab_file(uploaded)
        except (LabImportError, UnicodeDecodeError) as error:
            messages.error(request, f"Could not import results: {error}")
            return redirect("lab_comparison", pk=patient.pk)

    uploaded.seek(0)
    attachment = LabAttachment(
        patient=patient, file=uploaded, original_name=get_valid_filename(uploaded.name)
    )
    with transaction.atomic():
        attachment.save()
        for item in parsed_results:
            LabResult.objects.create(
                patient=patient,
                collected_at=item["collected_at"] or date.today(),
                test_name=item["test_name"],
                value=item["value"],
                unit=item["unit"],
                reference_range=item["reference_range"],
                source_file=attachment,
            )
    if parsed_results:
        messages.success(
            request, f"Uploaded file and imported {len(parsed_results)} lab result(s)."
        )
    else:
        messages.success(request, "Lab attachment uploaded.")
    return redirect("lab_comparison", pk=patient.pk)


@login_required
def attachment_download(request, pk):
    attachment = get_object_or_404(LabAttachment, pk=pk)
    try:
        file_handle = attachment.file.open("rb")
    except (FileNotFoundError, OSError) as error:
        raise Http404("Attachment is unavailable.") from error
    return FileResponse(file_handle, as_attachment=True, filename=attachment.original_name)
