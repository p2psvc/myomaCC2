import io
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .lab_import import LabImportError, parse_lab_file
from .models import LabResult, Patient, RecordAuditEvent, StaffProfile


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
            father_name="Known Father",
            sex=Patient.Sex.UNSPECIFIED,
        )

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

    def test_search_finds_patient_by_father_name(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("patient_list"), {"q": "Known Father"})
        self.assertContains(response, self.patient.patient_number)

    def test_detail_shows_father_and_calculated_age(self):
        self.client.force_login(self.user)
        self.patient.date_of_birth = timezone.localdate().replace(
            year=timezone.localdate().year - 30
        )
        self.patient.save()
        response = self.client.get(reverse("patient_detail", args=[self.patient.pk]))
        self.assertContains(response, "Father / guardian")
        self.assertContains(response, "Known Father")
        self.assertContains(response, "30 years")

    def test_patient_form_rejects_future_birth_date(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("patient_create"),
            {
                "first_name": "Future",
                "last_name": "Date",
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

    def test_export_is_not_available_to_anonymous_user(self):
        response = self.client.get(reverse("lab_export", args=[self.patient.pk]))
        self.assertEqual(response.status_code, 302)

    def test_can_record_visit_with_medicine(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("encounter_create", args=[self.patient.pk]),
            {
                "visit_date": "2026-01-10",
                "clinician": str(self.doctor.pk),
                "complaints": "Sample complaint",
                "findings": "Sample finding",
                "assessment": "Sample assessment",
                "treatment_changes": "Sample adjustment",
                "plan": "Review at next visit",
                "next_lab_check": "2026-02-10",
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
        self.assertEqual(encounter.created_by, self.user)
        self.assertEqual(encounter.updated_by, self.user)
        event = RecordAuditEvent.objects.get(encounter=encounter)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.action, RecordAuditEvent.Action.ENCOUNTER_CREATED)

    def test_visit_edit_records_editing_staff_and_audit_event(self):
        self.client.force_login(self.user)
        encounter = self.patient.encounters.create(
            visit_date=date(2026, 1, 10),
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
                "visit_date": "2026-01-10",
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
                "sex": Patient.Sex.UNSPECIFIED,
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
                "sex": Patient.Sex.UNSPECIFIED,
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
