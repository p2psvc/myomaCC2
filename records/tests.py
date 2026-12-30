import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .forms import EncounterForm, PatientForm
from .lab_import import LabImportError, parse_lab_file
from .models import (
    ClinicBranch,
    Encounter,
    LabAttachment,
    LabResult,
    Medication,
    Patient,
    RecordAuditEvent,
    StaffProfile,
)


class LabImportTests(TestCase):
    def csv_upload(self, content, name="results.csv"):
        return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")

    def test_parses_csv_rows_and_optional_fields(self):
        upload = self.csv_upload(
            "test_name,value,unit,reference_range,collected_at\n"
            "Hemoglobin,13.2,g/dL,12-16,2026-01-10\n"
        )
        results = parse_lab_file(upload)
        self.assertEqual(results[0]["test_name"], "Hemoglobin")
        self.assertEqual(results[0]["value"], "13.2")
        self.assertEqual(results[0]["collected_at"], date(2026, 1, 10))

    def test_rejects_missing_required_columns(self):
        upload = self.csv_upload("test_name,unit\nHemoglobin,g/dL\n")
        with self.assertRaisesRegex(LabImportError, "Missing required"):
            parse_lab_file(upload)

    def test_rejects_incomplete_result_row(self):
        upload = self.csv_upload("test_name,value\nHemoglobin,\n")
        with self.assertRaisesRegex(LabImportError, "Row 2"):
            parse_lab_file(upload)

    def test_parses_xlsx_date_cells(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["test_name", "value", "unit", "collected_at"])
        sheet.append(["Platelets", 220, "10^9/L", date(2026, 2, 3)])
        content = io.BytesIO()
        workbook.save(content)
        upload = SimpleUploadedFile("labs.xlsx", content.getvalue())
        results = parse_lab_file(upload)
        self.assertEqual(results[0]["test_name"], "Platelets")
        self.assertEqual(results[0]["value"], "220")
        self.assertEqual(results[0]["collected_at"], date(2026, 2, 3))

    def test_rejects_corrupt_xlsx_with_useful_error(self):
        upload = SimpleUploadedFile("labs.xlsx", b"not an excel workbook")
        with self.assertRaisesRegex(LabImportError, "could not be read"):
            parse_lab_file(upload)


class PatientRecordViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="clinician", password="safe-test-password-123"
        )
        self.doctor = StaffProfile.objects.create(
            user=self.user,
            display_name="Dr Sample",
            role=StaffProfile.Role.DOCTOR,
        )
        self.patient = Patient.objects.create(
            first_name="Sample",
            last_name="Patient",
            branch="TRSD",
            father_name="Known Father",
            sex=Patient.Sex.UNSPECIFIED,
        )

    def test_patient_and_encounter_models_default_to_myoma_branch(self):
        patient = Patient.objects.create(
            first_name="Default",
            last_name="Patient",
        )
        encounter = Encounter.objects.create(
            patient=patient,
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
        )
        self.assertEqual(patient.branch, ClinicBranch.MYOMA)
        self.assertEqual(encounter.branch, ClinicBranch.MYOMA)

    def test_patient_and_encounter_forms_default_blank_branch_to_myoma(self):
        patient_form = PatientForm(
            data={
                "first_name": "Default",
                "last_name": "Form",
                "branch": "",
                "sex": Patient.Sex.UNSPECIFIED,
            }
        )
        self.assertTrue(patient_form.is_valid(), patient_form.errors)
        self.assertEqual(patient_form.cleaned_data["branch"], ClinicBranch.MYOMA)

        encounter_form = EncounterForm(
            data={
                "visit_date": timezone.localdate().isoformat(),
                "branch": "",
                "clinician": str(self.doctor.pk),
            }
        )
        self.assertTrue(encounter_form.is_valid(), encounter_form.errors)
        self.assertEqual(encounter_form.cleaned_data["branch"], ClinicBranch.MYOMA)

    def test_age_uses_local_today_and_handles_birthday_boundary(self):
        today = timezone.localdate()
        self.patient.date_of_birth = today.replace(year=today.year - 30) + timedelta(
            days=1
        )
        self.assertEqual(self.patient.age, 29)
        self.patient.date_of_birth = today.replace(year=today.year - 30)
        self.assertEqual(self.patient.age, 30)
        self.patient.date_of_birth = None
        self.assertIsNone(self.patient.age)
        self.patient.date_of_birth = today + timedelta(days=1)
        self.assertIsNone(self.patient.age)

    def test_patient_record_requires_login(self):
        response = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_logged_in_clinician_can_open_and_search_record(self):
        self.client.force_login(self.user)
        detail = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        search = self.client.get(reverse("patient_list"), {"q": "Sample"})
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, self.patient.patient_number)
        self.assertContains(search, "Sample")
        self.assertContains(search, "Known Father")

    def test_patient_number_uses_clinic_serial_format(self):
        self.assertRegex(self.patient.patient_number, r"^MMC-\d{4}-\d{6,}$")

    def test_search_does_not_match_father_contact_or_patient_number(self):
        self.client.force_login(self.user)
        self.patient.phone = "555-0100"
        self.patient.emergency_contact = "Emergency Person"
        self.patient.save()
        for query in ("Known Father", "Emergency Person", "555-0100", self.patient.patient_number):
            with self.subTest(query=query):
                response = self.client.get(reverse("patient_list"), {"q": query})
                self.assertEqual(response.context["patients"].count(), 0)

    def test_search_matches_first_then_last_name_and_reverse_order(self):
        Patient.objects.create(first_name="Zaw Min", last_name="Aung")
        self.client.force_login(self.user)
        for query in ("zaw aung", "aung zaw", "ZAW AUN"):
            with self.subTest(query=query):
                response = self.client.get(reverse("patient_list"), {"q": query})
                self.assertContains(response, "Zaw Min Aung")

    def test_detail_shows_father_and_calculated_age(self):
        self.client.force_login(self.user)
        self.patient.date_of_birth = timezone.localdate().replace(
            year=timezone.localdate().year - 30
        )
        self.patient.email = "hidden.patient@example.invalid"
        self.patient.save()
        response = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertContains(response, "Known Father")
        self.assertContains(response, "30 years")
        self.assertContains(response, "patient-summary")
        self.assertContains(response, "TRSD")
        self.assertNotContains(response, "Patient details")
        self.assertNotContains(response, "<dt>")
        self.assertNotContains(response, "Email")
        self.assertNotContains(response, self.patient.email)

    def test_visit_header_shows_doctor_next_to_visit_date(self):
        self.patient.encounters.create(
            visit_date=timezone.localdate(),
            branch="TRSD",
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
            complaints="Sample complaint",
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertContains(
            response,
            '<span class="visit-clinician">Dr Sample</span> <span class="visit-branch" aria-label="Visit branch">TRSD</span>',
            html=True,
        )
        self.assertContains(response, str(timezone.localdate().year))
        self.assertContains(response, "visit-notes-grid")
        self.assertContains(response, "<h4>Complaints</h4>", html=True)

    def test_visit_print_view_excludes_clinician_and_audit_metadata(self):
        encounter = self.patient.encounters.create(
            visit_date=timezone.localdate(),
            branch="TRSD",
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
            complaints="Print complaint",
            findings="Print finding",
            treatment_changes="Print treatment",
            plan="Print special note",
            next_lab_check=timezone.localdate() + timedelta(days=30),
            weight_kg="72.40",
            height_cm="170.0",
        )
        encounter.medications.create(
            name="Sample tablet",
            dose="One tablet",
            route="Oral",
            frequency="Daily",
            duration="Five days",
            instructions="After food",
        )
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("encounter_print", args=[self.patient.pk, encounter.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Print complaint")
        self.assertContains(response, "Print finding")
        self.assertContains(response, "Print treatment")
        self.assertContains(response, "Print special note")
        self.assertContains(response, "Sample tablet")
        self.assertContains(response, "Next lab check")
        self.assertContains(response, "Visit measurements")
        self.assertContains(response, "72.40 kg")
        self.assertNotContains(response, "Dr Sample")
        self.assertNotContains(response, "created_by")
        self.assertNotContains(response, "Recorded")

    def test_patient_list_bolds_calculated_age_and_emergency_contact(self):
        self.patient.date_of_birth = timezone.localdate().replace(
            year=timezone.localdate().year - 30
        )
        self.patient.emergency_contact = "Emergency Person"
        self.patient.save()
        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_list"))
        self.assertContains(response, "<strong>30</strong>", html=True)
        self.assertContains(response, "<strong>Emergency Person</strong>", html=True)

    def test_patient_form_rejects_future_birth_date(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("patient_create"),
            {
                "first_name": "Future",
                "last_name": "Date",
                "branch": "TRSD",
                "date_of_birth": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "father_name": "",
                "sex": Patient.Sex.UNSPECIFIED,
                "phone": "",
                "email": "",
                "address": "",
                "emergency_contact": "",
                "notes": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Date of birth cannot be in the future.")
        self.assertFalse(Patient.objects.filter(first_name="Future").exists())


    def test_csv_upload_imports_results_and_serves_download_authenticated(self):
        self.client.force_login(self.user)
        upload = SimpleUploadedFile(
            "labs.csv",
            (
                b"test_name,value,unit,reference_range,collected_at\n"
                b"Hemoglobin,13.2,g/dL,12-16,2026-01-10\n"
            ),
            content_type="text/csv",
        )
        response = self.client.post(
            reverse("lab_upload", args=[self.patient.pk]), {"file": upload}
        )
        self.assertRedirects(
            response, reverse("lab_comparison", args=[self.patient.pk])
        )
        self.assertEqual(LabResult.objects.filter(patient=self.patient).count(), 1)
        comparison = self.client.get(
            reverse("lab_comparison", args=[self.patient.pk])
        )
        self.assertContains(comparison, "Hemoglobin")
        exported = self.client.get(reverse("lab_export", args=[self.patient.pk]))
        self.assertEqual(exported.status_code, 200)
        self.assertIn(b"Hemoglobin", exported.content)
        excel = self.client.get(reverse("lab_export_xlsx", args=[self.patient.pk]))
        self.assertEqual(excel.status_code, 200)
        self.assertIn(b"PK", excel.content[:2])
        exported_workbook = load_workbook(io.BytesIO(excel.content), read_only=True)
        self.assertEqual(exported_workbook.active["A2"].value, "Hemoglobin")
        exported_workbook.close()
        attachment = self.patient.lab_attachments.get()
        download = self.client.get(
            reverse("attachment_download", args=[attachment.pk])
        )
        self.assertEqual(download.status_code, 200)

    def test_lab_exports_treat_formula_like_values_as_text(self):
        LabResult.objects.create(
            patient=self.patient,
            collected_at=timezone.localdate(),
            test_name='=HYPERLINK("https://example.invalid","open")',
            value="=1+1",
        )
        self.client.force_login(self.user)
        csv_response = self.client.get(reverse("lab_export", args=[self.patient.pk]))
        self.assertIn(b"'=HYPERLINK", csv_response.content)
        self.assertIn(b"'=1+1", csv_response.content)

        xlsx_response = self.client.get(
            reverse("lab_export_xlsx", args=[self.patient.pk])
        )
        workbook = load_workbook(io.BytesIO(xlsx_response.content), read_only=True)
        exported_row = next(workbook.active.iter_rows(min_row=2, values_only=True))
        self.assertTrue(exported_row[0].startswith("'="))
        self.assertTrue(exported_row[3].startswith("'="))
        workbook.close()

    def test_export_is_not_available_to_anonymous_user(self):
        response = self.client.get(reverse("lab_export", args=[self.patient.pk]))
        self.assertEqual(response.status_code, 302)

    def test_can_record_visit_with_medicine(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": timezone.localdate().isoformat(),
                "branch": "TRSD",
                "clinician": str(self.doctor.pk),
                "complaints": "Sample complaint",
                "findings": "Sample finding",
                "assessment": "Sample assessment",
                "treatment_changes": "Sample adjustment",
                "plan": "Review at next visit",
                "next_lab_check": "2026-02-10",
                "weight_kg": "72.40",
                "height_cm": "170.0",
                "systolic_bp": "120",
                "diastolic_bp": "80",
                "pulse_rate": "72",
                "temperature_c": "36.8",
                "respiratory_rate": "16",
                "oxygen_saturation": "98.5",
                "medications-TOTAL_FORMS": "1",
                "medications-INITIAL_FORMS": "0",
                "medications-0-name": "Sample medicine",
                "medications-0-dose": "1 tablet",
                "medications-0-route": "oral",
                "medications-0-frequency": "daily",
                "medications-0-duration": "7 days",
                "medications-0-instructions": "With food",
                "medications-0-id": "",
            },
        )
        self.assertRedirects(response, reverse("patient_detail", args=[self.patient.pk]))
        self.assertContains(
            self.client.get(reverse("patient_detail", args=[self.patient.pk])),
            "Sample medicine",
        )
        self.assertContains(
            self.client.get(reverse("patient_detail", args=[self.patient.pk])),
            "medicine-table",
        )
        encounter = self.patient.encounters.get()
        self.assertEqual(encounter.clinician, self.doctor)
        self.assertEqual(encounter.weight_kg, Decimal("72.40"))
        self.assertEqual(encounter.systolic_bp, 120)
        self.assertEqual(str(encounter.bmi), "25.1")
        self.assertEqual(encounter.created_by, self.user)
        self.assertEqual(encounter.updated_by, self.user)
        event = RecordAuditEvent.objects.get(encounter=encounter)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.action, RecordAuditEvent.Action.ENCOUNTER_CREATED)
        self.assertContains(
            self.client.get(reverse("patient_detail", args=[self.patient.pk])),
            "Recorded",
        )

    def test_doctor_identity_and_record_time_are_readonly_on_new_visit(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("encounter_create", args=[self.patient.pk])
        )
        self.assertContains(response, 'value="Dr Sample" readonly')
        self.assertContains(response, "Recording time (preview)")
        self.assertContains(response, "read-only")
        self.assertNotContains(response, 'name="clinician"')

    def test_doctor_cannot_change_attributed_doctor_by_forging_post(self):
        other_user = get_user_model().objects.create_user(
            username="other-doctor", password="safe-test-password-987"
        )
        other_doctor = StaffProfile.objects.create(
            user=other_user,
            display_name="Dr Other",
            role=StaffProfile.Role.DOCTOR,
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": timezone.localdate().isoformat(),
                "branch": "TRSD",
                "clinician": str(other_doctor.pk),
                "complaints": "Sample complaint",
                "findings": "",
                "assessment": "",
                "treatment_changes": "",
                "plan": "",
                "next_lab_check": "",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertRedirects(
            response, reverse("patient_detail", args=[self.patient.pk])
        )
        self.assertEqual(self.patient.encounters.get().clinician, self.doctor)

    def test_only_superusers_can_edit_past_visits(self):
        encounter = self.patient.encounters.create(
            visit_date=timezone.localdate() - timedelta(days=1),
            branch="TRSD",
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
            complaints="Historical note",
        )
        self.client.force_login(self.user)

        detail = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertContains(detail, "Past visit — system administrator edits only")
        self.assertNotContains(detail, reverse("encounter_edit", args=[self.patient.pk, encounter.pk]))
        edit_url = reverse("encounter_edit", args=[self.patient.pk, encounter.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 403)
        self.assertEqual(
            self.client.post(edit_url, {"complaints": "Unauthorized change"}).status_code,
            403,
        )
        encounter.refresh_from_db()
        self.assertEqual(encounter.complaints, "Historical note")

    def test_superuser_without_staff_profile_can_edit_past_visit(self):
        admin_user = get_user_model().objects.create_superuser(
            username="system-admin",
            email="system-admin@example.invalid",
            password="safe-test-password-123",
        )
        encounter = self.patient.encounters.create(
            visit_date=timezone.localdate() - timedelta(days=30),
            branch="TRSD",
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
            complaints="Before",
        )
        self.client.force_login(admin_user)
        edit_url = reverse("encounter_edit", args=[self.patient.pk, encounter.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        response = self.client.post(
            edit_url,
            {
                "visit_date": encounter.visit_date.isoformat(),
                "branch": "SPTT",
                "clinician": str(self.doctor.pk),
                "complaints": "Admin update",
                "findings": "",
                "assessment": "",
                "treatment_changes": "",
                "plan": "",
                "next_lab_check": "",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertRedirects(response, reverse("patient_detail", args=[self.patient.pk]))
        encounter.refresh_from_db()
        self.assertEqual(encounter.complaints, "Admin update")
        self.assertEqual(encounter.branch, "SPTT")
        self.assertEqual(encounter.clinician, self.doctor)
        self.assertEqual(encounter.updated_by, admin_user)

    def test_patient_and_visit_forms_use_myoma_when_branch_is_blank(self):
        self.client.force_login(self.user)
        patient_response = self.client.post(
            reverse("patient_create"),
            {
                "first_name": "Branch",
                "last_name": "Missing",
                "sex": Patient.Sex.UNSPECIFIED,
            },
        )
        self.assertRedirects(patient_response, reverse("patient_detail", args=[Patient.objects.get(
            first_name="Branch", last_name="Missing"
        ).pk]))
        patient = Patient.objects.get(first_name="Branch", last_name="Missing")
        self.assertEqual(patient.branch, ClinicBranch.MYOMA)

        visit_response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": timezone.localdate().isoformat(),
                "branch": "",
                "clinician": str(self.doctor.pk),
                "complaints": "",
                "findings": "",
                "assessment": "",
                "treatment_changes": "",
                "plan": "",
                "next_lab_check": "",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertRedirects(
            visit_response,
            reverse("patient_detail", args=[self.patient.pk]),
        )
        self.assertEqual(
            self.patient.encounters.get().branch,
            ClinicBranch.MYOMA,
        )

    def test_visit_vital_signs_validate_ranges_and_blood_pressure_order(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": timezone.localdate().isoformat(),
                "branch": "TRSD",
                "clinician": str(self.doctor.pk),
                "weight_kg": "700",
                "systolic_bp": "80",
                "diastolic_bp": "120",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("weight_kg", response.context["form"].errors)
        self.assertIn("diastolic_bp", response.context["form"].errors)
        self.assertFalse(self.patient.encounters.exists())

    def test_non_superuser_cannot_record_a_past_dated_visit(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "branch": "TRSD",
                "clinician": str(self.doctor.pk),
                "complaints": "Past visit",
                "findings": "",
                "assessment": "",
                "treatment_changes": "",
                "plan": "",
                "next_lab_check": "",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("visit_date", response.context["form"].errors)
        self.assertFalse(self.patient.encounters.exists())

    def test_visit_edit_records_editing_staff_and_audit_event(self):
        self.client.force_login(self.user)
        encounter = self.patient.encounters.create(
            visit_date=timezone.localdate(),
            branch="TRSD",
            clinician=self.doctor,
            created_by=self.user,
            updated_by=self.user,
            complaints="Before",
        )
        response = self.client.post(
            reverse(
                "encounter_edit", args=[self.patient.pk, encounter.pk]
            ),
            {
                "visit_date": timezone.localdate().isoformat(),
                "branch": "TRSD",
                "clinician": str(self.doctor.pk),
                "complaints": "After",
                "findings": "",
                "assessment": "",
                "treatment_changes": "",
                "plan": "",
                "next_lab_check": "",
                "medications-TOTAL_FORMS": "0",
                "medications-INITIAL_FORMS": "0",
            },
        )
        self.assertRedirects(
            response, reverse("patient_detail", args=[self.patient.pk])
        )
        encounter.refresh_from_db()
        self.assertEqual(encounter.complaints, "After")
        self.assertEqual(encounter.updated_by, self.user)
        event = RecordAuditEvent.objects.get(encounter=encounter)
        self.assertEqual(event.action, RecordAuditEvent.Action.ENCOUNTER_UPDATED)
        self.assertIn("complaints", event.changed_fields)

    def test_patient_registration_and_edit_track_staff_and_change_time(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("patient_create"),
            {
                "first_name": "New",
                "last_name": "Registration",
                "branch": "SPTT",
                "sex": Patient.Sex.UNSPECIFIED,
                "weight_kg": "68.50",
                "height_cm": "165.0",
                "systolic_bp": "118",
                "diastolic_bp": "76",
                "phone": "",
                "email": "",
                "address": "",
                "emergency_contact": "",
                "notes": "",
            },
        )
        created = Patient.objects.get(first_name="New")
        self.assertRedirects(response, reverse("patient_detail", args=[created.pk]))
        self.assertEqual(created.created_by, self.user)
        self.assertEqual(created.updated_by, self.user)
        self.assertEqual(created.weight_kg, Decimal("68.50"))
        self.assertEqual(created.systolic_bp, 118)
        self.assertEqual(str(created.bmi), "25.2")
        initial_updated_at = created.updated_at
        self.assertEqual(
            created.audit_events.get().action, RecordAuditEvent.Action.PATIENT_CREATED
        )

        Patient.objects.filter(pk=created.pk).update(
            updated_at=initial_updated_at - timedelta(days=1)
        )
        response = self.client.post(
            reverse("patient_edit", args=[created.pk]),
            {
                "first_name": "New",
                "last_name": "Registration",
                "branch": "MTA",
                "sex": Patient.Sex.UNSPECIFIED,
                "weight_kg": "67.90",
                "height_cm": "165.0",
                "systolic_bp": "116",
                "diastolic_bp": "74",
                "phone": "555-0100",
                "email": "",
                "address": "",
                "emergency_contact": "",
                "notes": "",
            },
        )
        self.assertRedirects(response, reverse("patient_detail", args=[created.pk]))
        created.refresh_from_db()
        self.assertEqual(created.phone, "555-0100")
        self.assertEqual(created.weight_kg, Decimal("67.90"))
        self.assertEqual(created.updated_by, self.user)
        self.assertGreater(created.updated_at, initial_updated_at)
        edit_event = created.audit_events.first()
        self.assertEqual(edit_event.action, RecordAuditEvent.Action.PATIENT_UPDATED)
        self.assertIn("phone", edit_event.changed_fields)

    def test_encounter_form_renders_medication_chart(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("encounter_create", args=[self.patient.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "medicine-form-table")
        self.assertContains(response, "Add medicine")
        self.assertContains(response, "Visit measurements")
        self.assertContains(response, "Oxygen saturation (%)")

    def test_staff_can_update_own_display_name_and_password(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("account_profile"), {"display_name": "Dr Updated"}
        )
        self.assertRedirects(response, reverse("account_profile"))
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.display_name, "Dr Updated")

        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "safe-test-password-123",
                "new_password1": "new-safe-test-password-456",
                "new_password2": "new-safe-test-password-456",
            },
        )
        self.assertRedirects(response, reverse("password_change_done"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("new-safe-test-password-456"))
        self.assertNotEqual(self.user.password, "new-safe-test-password-456")
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_password_change_rejects_incorrect_current_password(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "incorrect-password",
                "new_password1": "new-safe-test-password-456",
                "new_password2": "new-safe-test-password-456",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your old password was entered incorrectly.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("safe-test-password-123"))

    def test_staff_profile_form_cannot_change_role_or_active_status(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("account_profile"),
            {
                "display_name": "Dr Updated",
                "role": StaffProfile.Role.CLINIC_STAFF,
                "active": "False",
            },
        )
        self.assertRedirects(response, reverse("account_profile"))
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.display_name, "Dr Updated")
        self.assertEqual(self.doctor.role, StaffProfile.Role.DOCTOR)
        self.assertTrue(self.doctor.active)

    def test_doctor_master_list_shows_active_doctors(self):
        inactive_user = get_user_model().objects.create_user(
            username="inactive-doctor", password="safe-test-password-987"
        )
        StaffProfile.objects.create(
            user=inactive_user,
            display_name="Dr Inactive",
            role=StaffProfile.Role.DOCTOR,
            active=False,
        )
        no_password_user = get_user_model().objects.create_user(
            username="no-password-doctor", password=None
        )
        StaffProfile.objects.create(
            user=no_password_user,
            display_name="Dr No Password",
            role=StaffProfile.Role.DOCTOR,
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("doctor_list"))
        self.assertContains(response, "Dr Sample")
        self.assertContains(response, "Dr Inactive")
        self.assertContains(response, "Dr No Password")
        self.assertContains(response, "Password not set")
        self.assertContains(response, "Inactive")

    def test_admin_can_register_doctor_with_individual_hashed_login(self):
        admin_user = get_user_model().objects.create_superuser(
            username="clinic-admin",
            email="admin@example.invalid",
            password="Admin-safe-password-995!",
        )
        self.client.force_login(admin_user)
        password = "Doctor-Unique-password-687!"
        response = self.client.post(
            reverse("doctor_create"),
            {
                "username": "doctor-new",
                "display_name": "Dr New",
                "phone": "555-0147",
                "email": "doctor@example.invalid",
                "password1": password,
                "password2": password,
            },
        )
        self.assertRedirects(response, reverse("doctor_list"))
        doctor = StaffProfile.objects.get(user__username="doctor-new")
        self.assertEqual(doctor.role, StaffProfile.Role.DOCTOR)
        self.assertTrue(doctor.active)
        self.assertEqual(doctor.phone, "555-0147")
        self.assertTrue(doctor.user.check_password(password))
        self.assertNotEqual(doctor.user.password, password)
        self.assertFalse(doctor.user.is_staff)
        self.assertFalse(doctor.user.is_superuser)
        self.client.logout()
        self.assertTrue(self.client.login(username="doctor-new", password=password))

    def test_admin_can_link_existing_admin_login_and_retain_or_reset_password(self):
        admin_user = get_user_model().objects.create_superuser(
            username="clinic-admin",
            email="admin@example.invalid",
            password="Admin-safe-password-995!",
        )
        existing_user = get_user_model().objects.create_superuser(
            username="existing-doctor-login",
            email="old@example.invalid",
            password="Existing-safe-password-772!",
        )
        self.client.force_login(admin_user)
        response = self.client.post(
            reverse("doctor_create"),
            {
                "username": existing_user.username,
                "display_name": "Dr Linked",
                "phone": "555-0109",
                "email": "doctor@example.invalid",
                "password1": "",
                "password2": "",
                "confirm_downgrade": "on",
            },
        )
        self.assertRedirects(response, reverse("doctor_list"))
        existing_user.refresh_from_db()
        doctor = StaffProfile.objects.get(user=existing_user)
        self.assertEqual(doctor.phone, "555-0109")
        self.assertFalse(existing_user.is_staff)
        self.assertFalse(existing_user.is_superuser)
        self.assertTrue(existing_user.is_active)
        self.assertTrue(existing_user.check_password("Existing-safe-password-772!"))
        self.client.logout()
        self.assertTrue(
            self.client.login(
                username=existing_user.username,
                password="Existing-safe-password-772!",
            )
        )

    def test_unlinked_existing_logins_are_visible_to_admin_for_registration(self):
        admin_user = get_user_model().objects.create_superuser(
            username="clinic-admin",
            email="admin@example.invalid",
            password="Admin-safe-password-995!",
        )
        get_user_model().objects.create_user(
            username="unlinked-doctor", password="Existing-safe-password-772!"
        )
        self.client.force_login(admin_user)
        response = self.client.get(reverse("doctor_list"))
        self.assertContains(response, "Existing logins without a doctor profile")
        self.assertContains(response, "unlinked-doctor")
        self.assertContains(response, "?username=unlinked-doctor")

    def test_admin_can_reset_password_for_existing_doctor_profile(self):
        admin_user = get_user_model().objects.create_superuser(
            username="clinic-admin",
            email="admin@example.invalid",
            password="Admin-safe-password-995!",
        )
        self.client.force_login(admin_user)
        password = "Doctor-Recovered-password-555!"
        response = self.client.post(
            reverse("doctor_edit", args=[self.doctor.pk]),
            {
                "display_name": self.doctor.display_name,
                "phone": "555-0110",
                "email": self.user.email,
                "active": "on",
                "new_password1": password,
                "new_password2": password,
            },
        )
        self.assertRedirects(response, reverse("doctor_list"))
        self.user.refresh_from_db()
        self.doctor.refresh_from_db()
        self.assertTrue(self.user.check_password(password))
        self.assertEqual(self.doctor.phone, "555-0110")
        self.assertTrue(self.client.login(username=self.user.username, password=password))

    def test_non_admin_cannot_register_or_edit_doctor_accounts(self):
        self.client.force_login(self.user)
        create_response = self.client.get(reverse("doctor_create"))
        edit_response = self.client.get(
            reverse("doctor_edit", args=[self.doctor.pk])
        )
        self.assertEqual(create_response.status_code, 403)
        self.assertEqual(edit_response.status_code, 403)

    def test_admin_can_edit_deactivate_and_reset_doctor_login(self):
        admin_user = get_user_model().objects.create_superuser(
            username="clinic-admin",
            email="admin@example.invalid",
            password="Admin-safe-password-995!",
        )
        self.client.force_login(admin_user)
        password = "Doctor-Reset-password-687!"
        response = self.client.post(
            reverse("doctor_edit", args=[self.doctor.pk]),
            {
                "display_name": "Dr Updated",
                "email": "updated@example.invalid",
                "active": "",
                "new_password1": password,
                "new_password2": password,
            },
        )
        self.assertRedirects(response, reverse("doctor_list"))
        self.doctor.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.doctor.display_name, "Dr Updated")
        self.assertFalse(self.doctor.active)
        self.assertFalse(self.user.is_active)
        self.assertTrue(self.user.check_password(password))
        self.assertFalse(
            StaffProfile.objects.filter(
                pk=self.doctor.pk, role=StaffProfile.Role.CLINIC_STAFF
            ).exists()
        )

    def test_patient_list_paginates(self):
        Patient.objects.bulk_create(
            [
                Patient(first_name=f"Test{i}", last_name="Entry")
                for i in range(55)
            ]
        )
        self.client.force_login(self.user)
        first_page = self.client.get(reverse("patient_list"))
        second_page = self.client.get(reverse("patient_list"), {"page": "2"})
        self.assertContains(first_page, "Page 1 of 2")
        self.assertContains(second_page, "Page 2 of 2")

    def test_patient_list_page_size_can_be_25_or_50(self):
        Patient.objects.bulk_create(
            [Patient(first_name=f"Page{i}", last_name="Size") for i in range(60)]
        )
        self.client.force_login(self.user)
        for size, expected_count in ((25, 25), (50, 50)):
            with self.subTest(size=size):
                response = self.client.get(
                    reverse("patient_list"), {"per_page": str(size)}
                )
                self.assertEqual(response.context["per_page"], size)
                self.assertEqual(len(response.context["patients"]), expected_count)
                self.assertContains(response, f">{size}</option>", html=False)

    def test_patient_list_navigation_shows_twenty_page_window_and_group_jumps(self):
        Patient.objects.bulk_create(
            [Patient(first_name=f"Window{i}", last_name="Navigation") for i in range(525)]
        )
        self.client.force_login(self.user)
        first_window = self.client.get(
            reverse("patient_list"), {"per_page": "25"}
        )
        self.assertEqual(list(first_window.context["page_numbers"]), list(range(1, 21)))
        self.assertContains(first_window, 'aria-label="Next 20 pages"')

        second_window = self.client.get(
            reverse("patient_list"), {"per_page": "25", "page": "21", "q": "Window"}
        )
        self.assertEqual(list(second_window.context["page_numbers"]), [21])
        self.assertContains(second_window, 'aria-label="Previous 20 pages"')
        self.assertEqual(second_window.context["query"], "Window")
        self.assertEqual(second_window.context["per_page"], 25)


class DemoDataCommandTests(TestCase):
    def test_monthly_dataset_builds_and_imports_idempotently(self):
        with TemporaryDirectory() as temporary_root:
            dataset_folder = Path(temporary_root) / "monthly_demo_dataset_2026_q4"
            call_command(
                "build_monthly_demo_dataset",
                "--output-folder",
                str(dataset_folder),
                stdout=StringIO(),
            )
            self.assertTrue((dataset_folder / "patients.csv").is_file())
            self.assertTrue(dataset_folder.with_suffix(".zip").is_file())
            with (dataset_folder / "patients.csv").open(
                encoding="utf-8-sig", newline=""
            ) as source:
                patient_rows = list(csv.DictReader(source))
            with (dataset_folder / "visits.csv").open(
                encoding="utf-8-sig", newline=""
            ) as source:
                visit_rows = list(csv.DictReader(source))
            vital_fields = (
                "weight_kg",
                "height_cm",
                "systolic_bp",
                "diastolic_bp",
                "pulse_rate",
                "temperature_c",
                "respiratory_rate",
                "oxygen_saturation",
            )
            self.assertEqual(len(patient_rows), 30)
            self.assertTrue(
                all(row["first_name"].startswith(("U ", "Daw ")) for row in patient_rows)
            )
            self.assertTrue(
                all(row["branch"] == ClinicBranch.MYOMA for row in patient_rows)
            )
            self.assertTrue(
                all(row["branch"] == ClinicBranch.MYOMA for row in visit_rows)
            )
            self.assertTrue(
                all("Retired Myanmar school teacher" in row["notes"] for row in patient_rows)
            )
            self.assertTrue(
                all(all(row[field] for field in vital_fields) for row in patient_rows)
            )
            self.assertTrue(
                all(all(row[field] for field in vital_fields) for row in visit_rows)
            )
            for row in visit_rows:
                patient = next(
                    item for item in patient_rows if item["demo_ref"] == row["demo_ref"]
                )
                birth_date = date.fromisoformat(patient["date_of_birth"])
                visit_date = date.fromisoformat(row["visit_date"])
                age_at_visit = visit_date.year - birth_date.year - (
                    (visit_date.month, visit_date.day)
                    < (birth_date.month, birth_date.day)
                )
                self.assertGreater(age_at_visit, 65)

            preview = StringIO()
            call_command(
                "import_monthly_demo_dataset",
                "--folder",
                str(dataset_folder),
                stdout=preview,
            )
            self.assertIn("120 visits", preview.getvalue())
            self.assertFalse(Patient.objects.filter(is_demo=True).exists())

            call_command(
                "import_monthly_demo_dataset",
                "--folder",
                str(dataset_folder),
                "--confirm",
                stdout=StringIO(),
            )
            self.assertEqual(Patient.objects.filter(is_demo=True).count(), 30)
            self.assertEqual(
                Patient.objects.filter(is_demo=True, branch=ClinicBranch.MYOMA).count(),
                30,
            )
            self.assertEqual(Encounter.objects.count(), 120)
            self.assertEqual(
                Encounter.objects.filter(branch=ClinicBranch.MYOMA).count(), 120
            )
            self.assertEqual(Medication.objects.count(), 240)
            self.assertEqual(LabResult.objects.count(), 600)
            self.assertEqual(LabAttachment.objects.count(), 4)
            self.assertEqual(
                Patient.objects.filter(is_demo=True, weight_kg__isnull=False).count(),
                30,
            )
            self.assertEqual(
                Encounter.objects.filter(weight_kg__isnull=False).count(), 120
            )
            self.assertEqual(
                Patient.objects.filter(is_demo=True, encounters__isnull=True).count(),
                0,
            )

            repeated = StringIO()
            call_command(
                "import_monthly_demo_dataset",
                "--folder",
                str(dataset_folder),
                "--confirm",
                stdout=repeated,
            )
            self.assertIn("0 patients, 0 visits", repeated.getvalue())
            self.assertEqual(Patient.objects.filter(is_demo=True).count(), 30)

    def test_seed_command_is_repeat_safe_and_marks_synthetic_records(self):
        first_run = StringIO()
        call_command("seed_demo_data", "--count", "3", stdout=first_run)
        visit_counts = [
            patient.encounters.count()
            for patient in Patient.objects.filter(is_demo=True).order_by(
                "patient_number"
            )
        ]
        self.assertEqual(visit_counts, [4, 3, 4])

        patient = Patient.objects.get(email="demo-patient-1@example.invalid")
        self.assertEqual(patient.branch, ClinicBranch.MYOMA)
        anchor = patient.encounters.exclude(
            complaints__startswith="DEMO HISTORY VISIT "
        ).latest("visit_date")
        histories = patient.encounters.filter(
            complaints__startswith="DEMO HISTORY VISIT "
        )
        self.assertEqual(histories.count(), 3)
        for history in histories:
            marker_number = int(history.complaints.split()[3])
            month_difference = (
                (anchor.visit_date.year - history.visit_date.year) * 12
                + anchor.visit_date.month
                - history.visit_date.month
            )
            self.assertEqual(month_difference, marker_number)
            self.assertEqual(history.medications.count(), 1)

        repeated_run = StringIO()
        call_command("seed_demo_data", "--count", "3", stdout=repeated_run)
        self.assertIn("8 monthly history visit(s) added", first_run.getvalue())
        self.assertIn("0 monthly history visit(s) added", repeated_run.getvalue())

        demo_patients = Patient.objects.filter(is_demo=True)
        self.assertEqual(demo_patients.count(), 3)
        self.assertEqual(sum(patient.encounters.count() for patient in demo_patients), 11)
        self.assertEqual(
            sum(
                encounter.medications.count()
                for patient in demo_patients
                for encounter in patient.encounters.all()
            ),
            14,
        )
        recorder = get_user_model().objects.get(username="demo_seed_recorder")
        self.assertFalse(recorder.is_active)

    def test_seed_creates_only_clearly_marked_report_files(self):
        with TemporaryDirectory() as temporary_media:
            with override_settings(MEDIA_ROOT=temporary_media):
                call_command(
                    "seed_demo_data",
                    "--count",
                    "1",
                    "--with-sample-files",
                    stdout=StringIO(),
                )
                attachments = LabAttachment.objects.filter(
                    patient__email="demo-patient-1@example.invalid"
                )
                self.assertEqual(attachments.count(), 3)
                by_name = {item.original_name: item for item in attachments}
                png = by_name["DEMO_BLOOD_TEST_REPORT.png"].file
                self.assertEqual(png.read(8), b"\x89PNG\r\n\x1a\n")
                png.close()
                pdf = by_name["DEMO_SAMPLE_REPORT.pdf"].file
                self.assertEqual(pdf.read(8), b"%PDF-1.4")
                pdf.close()

    def test_remove_command_requires_confirmation(self):
        call_command("seed_demo_data", "--count", "1", stdout=StringIO())
        output = StringIO()
        call_command("remove_demo_data", stdout=output)
        self.assertIn("Preview only", output.getvalue())
        self.assertIn("Nothing was deleted", output.getvalue())
        self.assertEqual(Patient.objects.filter(is_demo=True).count(), 1)

    def test_remove_command_deletes_only_demo_rows_and_demo_files(self):
        with TemporaryDirectory() as temporary_media:
            with override_settings(MEDIA_ROOT=temporary_media):
                call_command(
                    "seed_demo_data",
                    "--count",
                    "1",
                    "--with-sample-files",
                    stdout=StringIO(),
                )
                real_patient = Patient.objects.create(
                    first_name="Keep",
                    last_name="Real Record",
                    is_demo=False,
                )
                retained_attachment = LabAttachment.objects.create(
                    patient=real_patient,
                    original_name="keep.txt",
                    file=ContentFile(b"not demo data", name="keep.txt"),
                )
                retained_path = Path(retained_attachment.file.path)

                call_command("remove_demo_data", "--confirm", stdout=StringIO())

                self.assertFalse(Patient.objects.filter(is_demo=True).exists())
                self.assertTrue(Patient.objects.filter(pk=real_patient.pk).exists())
                self.assertTrue(retained_path.exists())
                self.assertEqual(
                    LabAttachment.objects.filter(patient=real_patient).count(), 1
                )

    def test_remove_command_can_preview_and_delete_from_demo_sequence_number(self):
        call_command("seed_demo_data", "--count", "3", stdout=StringIO())
        real_patient = Patient.objects.create(
            first_name="Keep",
            last_name="Non-demo",
            is_demo=False,
        )
        preview = StringIO()
        call_command(
            "remove_demo_data",
            "--from-demo-number",
            "3",
            stdout=preview,
        )
        self.assertIn("1 patient(s) from demo sequence #3 and later", preview.getvalue())
        self.assertIn("Nothing was deleted", preview.getvalue())
        self.assertEqual(Patient.objects.filter(is_demo=True).count(), 3)

        call_command(
            "remove_demo_data",
            "--from-demo-number",
            "3",
            "--confirm",
            stdout=StringIO(),
        )
        self.assertTrue(
            Patient.objects.filter(email="demo-patient-1@example.invalid").exists()
        )
        self.assertTrue(
            Patient.objects.filter(email="demo-patient-2@example.invalid").exists()
        )
        self.assertFalse(
            Patient.objects.filter(email="demo-patient-3@example.invalid").exists()
        )
        self.assertTrue(Patient.objects.filter(pk=real_patient.pk).exists())

    def test_patient_email_can_be_null_and_registration_email_is_optional(self):
        patient = Patient.objects.create(
            first_name="No",
            last_name="Email",
            email=None,
        )
        self.assertIsNone(Patient.objects.get(pk=patient.pk).email)

    def test_demo_records_are_visibly_labeled_in_patient_views(self):
        call_command("seed_demo_data", "--count", "1", stdout=StringIO())
        demo_patient = Patient.objects.get(email="demo-patient-1@example.invalid")
        staff_user = get_user_model().objects.create_user(
            username="demo_viewer", password="test-password-for-demo-viewer"
        )
        self.client.force_login(staff_user)

        detail = self.client.get(reverse("patient_detail", args=[demo_patient.pk]))
        listing = self.client.get(reverse("patient_list"), {"q": demo_patient.first_name})

        self.assertContains(detail, "DEMO DATA")
        self.assertContains(detail, "not a real person")
        self.assertContains(listing, "DEMO")

    def test_theme_toggle_is_available_on_clinic_pages(self):
        staff_user = get_user_model().objects.create_user(
            username="theme_viewer", password="safe-test-password-987"
        )
        self.client.force_login(staff_user)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "data-theme-toggle")
        self.assertContains(response, "myoma-clinic-theme")
        self.assertContains(response, "records/theme.js")
