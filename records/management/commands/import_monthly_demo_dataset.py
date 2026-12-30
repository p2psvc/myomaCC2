import csv
import re
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from records.models import (
    ClinicBranch,
    Encounter,
    LabAttachment,
    LabResult,
    Medication,
    Patient,
    RecordAuditEvent,
    StaffProfile,
)

from .build_monthly_demo_dataset import SAFETY_NOTICE, first_sunday
from records.forms import VITAL_SIGN_FIELDS

REPORT_EXTENSIONS = {".png", ".pdf"}
REQUIRED_FIELDS = {
    "patients.csv": {
        "dataset_notice", "demo_ref", "first_name", "last_name", "branch",
        "date_of_birth", "father_name", "sex", "phone", "email", "address",
        "emergency_contact", "notes",
    },
    "visits.csv": {
        "dataset_notice", "demo_ref", "visit_ref", "visit_date", "branch",
        "complaints", "findings", "assessment", "treatment_changes", "plan",
        "next_lab_check",
    },
    "medications.csv": {
        "dataset_notice", "visit_ref", "line_number", "name", "dose", "route",
        "frequency", "duration", "instructions",
    },
    "lab_results.csv": {
        "dataset_notice", "demo_ref", "collected_at", "test_name", "value",
        "unit", "reference_range",
    },
    "attachments.csv": {
        "dataset_notice", "demo_ref", "file_path", "file_name", "note",
    },
}


def read_rows(folder, filename):
    path = folder / filename
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            missing = REQUIRED_FIELDS[filename] - set(reader.fieldnames or ())
            if missing:
                raise CommandError(
                    f"{filename} is missing required columns: {', '.join(sorted(missing))}."
                )
            return list(reader)
    except OSError as error:
        raise CommandError(f"Could not read {path}.") from error


class Command(BaseCommand):
    help = (
        "Preview or import the generated fictional 2026 monthly clinic CSV bundle. "
        "Requires --confirm to create records."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--folder",
            required=True,
            help="Folder containing patients.csv, visits.csv, and related files.",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Import the validated fictional data into the configured database.",
        )

    def handle(self, *args, **options):
        folder = Path(options["folder"]).resolve()
        if not folder.is_dir():
            raise CommandError(f"Dataset folder does not exist: {folder}")
        if not (folder / "DATASET_NOTICE.txt").is_file():
            raise CommandError("DATASET_NOTICE.txt is required; no records imported.")

        dataset = {
            filename: read_rows(folder, filename)
            for filename in REQUIRED_FIELDS
        }
        patients = dataset["patients.csv"]
        visits = dataset["visits.csv"]
        medications = dataset["medications.csv"]
        labs = dataset["lab_results.csv"]
        attachments = dataset["attachments.csv"]
        self.validate_dataset(folder, dataset)

        if not options["confirm"]:
            self.stdout.write(
                f"Preview only: {len(patients)} fictional patients, "
                f"{len(visits)} visits, {len(medications)} medication placeholders, "
                f"{len(labs)} lab rows, and {len(attachments)} sample reports. "
                "Nothing was imported. Re-run with --confirm to import."
            )
            return

        imported = self.import_dataset(folder, dataset)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo import complete: {imported['patients']} patients, "
                f"{imported['visits']} visits, {imported['medications']} medication "
                f"rows, {imported['labs']} lab rows, and "
                f"{imported['attachments']} report attachments added; added vital "
                f"signs to {imported['patient_vitals_updated']} existing demo "
                f"patients and {imported['visit_vitals_updated']} existing demo visits "
                "where those fields were blank. Existing nonblank measurements "
                "and all non-demo records were retained."
            )
        )

    def validate_dataset(self, folder, dataset):
        patients = dataset["patients.csv"]
        if len(patients) != 30:
            raise CommandError("This importer expects exactly 30 fictional patient rows.")
        expected_visits = {
            first_sunday(2026, month) for month in (9, 10, 11, 12)
        }
        patient_refs = set()
        date_of_births = {}
        for row in patients:
            if not row["dataset_notice"].startswith("FICTIONAL DEMO DATA ONLY"):
                raise CommandError("Patient rows must carry the fictional-data notice.")
            if not re.fullmatch(r"MONTHLY-DEMO-2026-\d{3}", row["demo_ref"]):
                raise CommandError(f"Invalid demo_ref: {row['demo_ref']!r}")
            if row["demo_ref"] in patient_refs:
                raise CommandError(f"Duplicate demo_ref: {row['demo_ref']}")
            patient_refs.add(row["demo_ref"])
            if row["branch"] not in ClinicBranch.values:
                raise CommandError(f"Unknown patient branch for {row['demo_ref']}.")
            if row["sex"] not in Patient.Sex.values:
                raise CommandError(f"Unknown sex value for {row['demo_ref']}.")
            if not row["notes"].startswith("FICTIONAL DEMO ONLY. Retired Myanmar school teacher"):
                raise CommandError(
                    "Patient notes must identify a fictional retired Myanmar school teacher."
                )
            patient_vitals = self.parse_vitals(row, Patient)
            if any(value is None for value in patient_vitals.values()):
                raise CommandError(
                    f"All optional vital signs must be populated for {row['demo_ref']}."
                )
            try:
                date_of_birth = date.fromisoformat(row["date_of_birth"])
            except ValueError as error:
                raise CommandError(f"Invalid birth date for {row['demo_ref']}.") from error
            date_of_births[row["demo_ref"]] = date_of_birth

        visit_refs = set()
        patient_visits = {demo_ref: set() for demo_ref in patient_refs}
        for row in dataset["visits.csv"]:
            if row["demo_ref"] not in patient_refs:
                raise CommandError(f"Visit references unknown patient {row['demo_ref']}.")
            if not row["dataset_notice"].startswith("FICTIONAL DEMO DATA ONLY"):
                raise CommandError("Visit rows must carry the fictional-data notice.")
            if not row["complaints"].startswith("FICTIONAL DEMO"):
                raise CommandError("Visit notes must visibly mark the data as fictional.")
            if row["branch"] not in ClinicBranch.values:
                raise CommandError(f"Unknown visit branch for {row['demo_ref']}.")
            visit_vitals = self.parse_vitals(row, Encounter)
            if any(value is None for value in visit_vitals.values()):
                raise CommandError(
                    f"All optional vital signs must be populated for {row['visit_ref']}."
                )
            visit_date = self.parse_date(row["visit_date"], "visit_date")
            birth_date = date_of_births[row["demo_ref"]]
            age_at_visit = (
                visit_date.year
                - birth_date.year
                - ((visit_date.month, visit_date.day) < (birth_date.month, birth_date.day))
            )
            if age_at_visit <= 65:
                raise CommandError(
                    f"{row['demo_ref']} must be older than 65 on every sample visit."
                )
            if visit_date not in expected_visits:
                raise CommandError(
                    f"{row['visit_ref']} is not on a Sep-Dec 2026 first Sunday."
                )
            if row["visit_ref"] in visit_refs:
                raise CommandError(f"Duplicate visit_ref: {row['visit_ref']}")
            visit_refs.add(row["visit_ref"])
            patient_visits[row["demo_ref"]].add(visit_date)
        if len(visit_refs) != 120 or any(
            dates != expected_visits for dates in patient_visits.values()
        ):
            raise CommandError(
                "Each of the 30 demo charts must have one visit on each of the "
                "four specified first Sundays."
            )

        for row in dataset["medications.csv"]:
            if row["visit_ref"] not in visit_refs:
                raise CommandError(f"Medication references unknown visit {row['visit_ref']}.")
            if not row["dataset_notice"].startswith("FICTIONAL DEMO DATA ONLY"):
                raise CommandError("Medication rows must carry the fictional-data notice.")
            if "NOT A PRESCRIPTION" not in row["instructions"]:
                raise CommandError("Medication placeholders must not look dispensable.")

        for row in dataset["lab_results.csv"]:
            if row["demo_ref"] not in patient_refs:
                raise CommandError(f"Lab row references unknown patient {row['demo_ref']}.")
            if not row["dataset_notice"].startswith("FICTIONAL DEMO DATA ONLY"):
                raise CommandError("Lab rows must carry the fictional-data notice.")
            if not row["test_name"].startswith("DEMO "):
                raise CommandError("Lab test names must be visibly prefixed with DEMO.")
            if "FICTIONAL" not in row["reference_range"]:
                raise CommandError("Lab reference ranges must be marked fictional.")
            self.parse_date(row["collected_at"], "collected_at")

        for row in dataset["attachments.csv"]:
            if row["demo_ref"] not in patient_refs:
                raise CommandError(f"Attachment references unknown patient {row['demo_ref']}.")
            if not row["dataset_notice"].startswith("FICTIONAL DEMO DATA ONLY"):
                raise CommandError("Attachment rows must carry the fictional-data notice.")
            file_name = Path(row["file_name"])
            relative = Path(row["file_path"])
            asset = (folder / relative).resolve()
            if (
                relative.is_absolute()
                or not asset.is_relative_to(folder)
                or file_name.name != row["file_name"]
                or file_name.suffix.lower() not in REPORT_EXTENSIONS
                or not row["file_name"].startswith("DEMO_")
                or not asset.is_file()
                or asset.stat().st_size > 10 * 1024 * 1024
            ):
                raise CommandError(
                    f"Invalid or missing fictional sample attachment {row['file_path']!r}."
                )

    @staticmethod
    def parse_date(value, field_name):
        try:
            return date.fromisoformat(value)
        except ValueError as error:
            raise CommandError(f"Invalid {field_name} date {value!r}.") from error

    @staticmethod
    def parse_vitals(row, model_class):
        values = {}
        try:
            for name in VITAL_SIGN_FIELDS:
                field = model_class._meta.get_field(name)
                raw_value = row.get(name, "").strip()
                values[name] = field.clean(raw_value or None, None)
            instance = model_class(**values)
            instance.clean()
        except (ValidationError, TypeError, ValueError) as error:
            raise CommandError(
                f"Invalid optional vital signs in {row.get('demo_ref', row.get('visit_ref'))}: {error}"
            ) from error
        return values

    def import_dataset(self, folder, dataset):
        User = get_user_model()
        with transaction.atomic():
            recorder, created = User.objects.get_or_create(
                username="demo_seed_recorder",
                defaults={
                    "email": "demo-recorder@example.invalid",
                    "is_active": False,
                },
            )
            if created:
                recorder.set_unusable_password()
                recorder.save(update_fields=["password"])
            elif recorder.is_active:
                raise CommandError(
                    "The reserved demo recorder login is active. "
                    "No dataset records were imported."
                )
            profile, _ = StaffProfile.objects.get_or_create(
                user=recorder,
                defaults={
                    "display_name": "Fictional Demo Dataset Recorder",
                    "role": StaffProfile.Role.DOCTOR,
                    "active": False,
                },
            )
            if profile.active:
                raise CommandError(
                    "The reserved demo recorder profile is active. "
                    "No dataset records were imported."
                )

            patient_by_ref = {}
            patient_count = 0
            patient_vitals_updated = 0
            for row in dataset["patients.csv"]:
                email = row["email"]
                patient = Patient.objects.filter(email=email).first()
                if patient is not None and not patient.is_demo:
                    raise CommandError(
                        f"{email} belongs to a non-demo patient; no real records changed."
                    )
                if patient is None:
                    patient = Patient.objects.create(
                        first_name=row["first_name"],
                        last_name=row["last_name"],
                        branch=row["branch"],
                        date_of_birth=self.parse_date(
                            row["date_of_birth"], "date_of_birth"
                        ),
                        father_name=row["father_name"],
                        sex=row["sex"],
                        phone=row["phone"],
                        email=email,
                        address=row["address"],
                        emergency_contact=row["emergency_contact"],
                        notes=row["notes"],
                        **self.parse_vitals(row, Patient),
                        is_demo=True,
                        created_by=recorder,
                        updated_by=recorder,
                    )
                    RecordAuditEvent.objects.create(
                        patient=patient,
                        actor=recorder,
                        action=RecordAuditEvent.Action.PATIENT_CREATED,
                        changed_fields=["demo_dataset_import"],
                    )
                    patient_count += 1
                else:
                    changed_vitals = []
                    for field_name, value in self.parse_vitals(row, Patient).items():
                        if getattr(patient, field_name) is None and value is not None:
                            setattr(patient, field_name, value)
                            changed_vitals.append(field_name)
                    if changed_vitals:
                        patient.updated_by = recorder
                        patient.save(
                            update_fields=[*changed_vitals, "updated_by", "updated_at"]
                        )
                        RecordAuditEvent.objects.create(
                            patient=patient,
                            actor=recorder,
                            action=RecordAuditEvent.Action.PATIENT_UPDATED,
                            changed_fields=changed_vitals,
                        )
                        patient_vitals_updated += 1
                patient_by_ref[row["demo_ref"]] = patient

            visit_by_ref = {}
            visit_count = 0
            visit_vitals_updated = 0
            for row in dataset["visits.csv"]:
                patient = patient_by_ref[row["demo_ref"]]
                visit_date = self.parse_date(row["visit_date"], "visit_date")
                visit_vitals = self.parse_vitals(row, Encounter)
                encounter, created = Encounter.objects.get_or_create(
                    patient=patient,
                    visit_date=visit_date,
                    complaints=row["complaints"],
                    defaults={
                        "branch": row["branch"],
                        "clinician": profile,
                        "created_by": recorder,
                        "updated_by": recorder,
                        "findings": row["findings"],
                        "assessment": row["assessment"],
                        "treatment_changes": row["treatment_changes"],
                        "plan": row["plan"],
                        **visit_vitals,
                        "next_lab_check": (
                            self.parse_date(row["next_lab_check"], "next_lab_check")
                            if row["next_lab_check"]
                            else None
                        ),
                    },
                )
                if created:
                    RecordAuditEvent.objects.create(
                        patient=patient,
                        encounter=encounter,
                        actor=recorder,
                        action=RecordAuditEvent.Action.ENCOUNTER_CREATED,
                        changed_fields=["demo_dataset_import"],
                    )
                    visit_count += 1
                else:
                    changed_vitals = []
                    for field_name, value in visit_vitals.items():
                        if getattr(encounter, field_name) is None and value is not None:
                            setattr(encounter, field_name, value)
                            changed_vitals.append(field_name)
                    if changed_vitals:
                        encounter.updated_by = recorder
                        encounter.save(
                            update_fields=[*changed_vitals, "updated_by", "updated_at"]
                        )
                        RecordAuditEvent.objects.create(
                            patient=patient,
                            encounter=encounter,
                            actor=recorder,
                            action=RecordAuditEvent.Action.ENCOUNTER_UPDATED,
                            changed_fields=changed_vitals,
                        )
                        visit_vitals_updated += 1
                visit_by_ref[row["visit_ref"]] = encounter

            medication_count = 0
            for row in dataset["medications.csv"]:
                _, created = Medication.objects.get_or_create(
                    encounter=visit_by_ref[row["visit_ref"]],
                    name=row["name"],
                    defaults={
                        "dose": row["dose"],
                        "route": row["route"],
                        "frequency": row["frequency"],
                        "duration": row["duration"],
                        "instructions": row["instructions"],
                    },
                )
                medication_count += int(created)

            lab_count = 0
            for row in dataset["lab_results.csv"]:
                _, created = LabResult.objects.get_or_create(
                    patient=patient_by_ref[row["demo_ref"]],
                    collected_at=self.parse_date(row["collected_at"], "collected_at"),
                    test_name=row["test_name"],
                    defaults={
                        "value": row["value"],
                        "unit": row["unit"],
                        "reference_range": row["reference_range"],
                    },
                )
                lab_count += int(created)

            attachment_count = 0
            for row in dataset["attachments.csv"]:
                patient = patient_by_ref[row["demo_ref"]]
                if LabAttachment.objects.filter(
                    patient=patient, original_name=row["file_name"]
                ).exists():
                    continue
                asset = (folder / row["file_path"]).resolve()
                attachment = LabAttachment(
                    patient=patient,
                    original_name=row["file_name"],
                )
                with asset.open("rb") as source:
                    attachment.file.save(
                        row["file_name"], File(source), save=True
                    )
                attachment_count += 1

        return {
            "patients": patient_count,
            "patient_vitals_updated": patient_vitals_updated,
            "visits": visit_count,
            "visit_vitals_updated": visit_vitals_updated,
            "medications": medication_count,
            "labs": lab_count,
            "attachments": attachment_count,
        }
