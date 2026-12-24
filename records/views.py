import csv
import io
from collections import defaultdict
from datetime import date
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST
from openpyxl import Workbook

from .forms import EncounterForm, MedicationFormSet, PatientForm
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
        patients = patients.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(patient_number__icontains=query)
            | Q(father_name__icontains=query)
            | Q(emergency_contact__icontains=query)
            | Q(phone__icontains=query)
            | Q(email__icontains=query)
        )
    page = Paginator(patients, PATIENTS_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        "records/patient_list.html",
        {"page": page, "patients": page.object_list, "query": query},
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
        request, "records/patient_form.html", {"form": form, "heading": "Register patient"}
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
        {"form": form, "heading": "Edit patient", "patient": patient},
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
        },
    )


def _encounter_form(request, patient, encounter=None):
    instance = encounter or Encounter(patient=patient)
    form = EncounterForm(request.POST or None, instance=instance)
    if encounter is None:
        staff_profile = getattr(request.user, "staff_profile", None)
        if (
            staff_profile
            and staff_profile.active
            and staff_profile.role == StaffProfile.Role.DOCTOR
        ):
            form.fields["clinician"].initial = staff_profile.pk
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
    return _encounter_form(request, patient, encounter)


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
            [row["name"], row["unit"], row["reference_range"], *row["values"]]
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
        sheet.append([row["name"], row["unit"], row["reference_range"], *row["values"]])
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
