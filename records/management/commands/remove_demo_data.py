from pathlib import Path
import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from records.models import (
    Encounter,
    LabAttachment,
    Patient,
    RecordAuditEvent,
    StaffProfile,
)


class Command(BaseCommand):
    help = (
        "Permanently remove patients explicitly marked as demo, their related "
        "records, audit entries, and uploaded demo attachments."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--from-demo-number",
            type=int,
            help=(
                "Select seeded demo charts starting with this demo sequence number "
                "(for example, 3 selects demo-patient-3 and later)."
            ),
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Confirm permanent deletion of the selected demo patients.",
        )

    def handle(self, *args, **options):
        start_number = options["from_demo_number"]
        if start_number is not None and start_number < 1:
            raise CommandError("--from-demo-number must be 1 or greater.")

        demo_patients = Patient.objects.filter(is_demo=True)
        if start_number is not None:
            selected_ids = []
            for patient_id, email in demo_patients.values_list("pk", "email"):
                match = re.fullmatch(
                    r"demo-patient-(\d+)@example\.invalid", email or ""
                )
                if match and int(match.group(1)) >= start_number:
                    selected_ids.append(patient_id)
            demo_patients = demo_patients.filter(pk__in=selected_ids)
        selection_description = (
            "demo patient(s)"
            if start_number is None
            else f"patient(s) from demo sequence #{start_number} and later"
        )
        total_patients = demo_patients.count()
        if not options["confirm"]:
            patient_ids = list(demo_patients.values_list("pk", flat=True))
            total_visits = Encounter.objects.filter(patient_id__in=patient_ids).count()
            total_attachments = LabAttachment.objects.filter(
                patient_id__in=patient_ids
            ).count()
            self.stdout.write(
                f"Preview only: would remove {total_patients} "
                f"{selection_description}, "
                f"{total_visits} visit(s), and {total_attachments} uploaded file(s). "
                "Nothing was deleted. Rerun with --confirm to proceed."
            )
            return

        patient_ids = list(demo_patients.values_list("pk", flat=True))
        if not patient_ids:
            self.stdout.write("No demo patients found; nothing to delete.")
            return

        media_root = Path(settings.MEDIA_ROOT).resolve()
        attachments = list(
            LabAttachment.objects.filter(patient_id__in=patient_ids)
        )
        files_to_delete = []
        for attachment in attachments:
            if not attachment.file:
                continue
            try:
                file_path = Path(attachment.file.path).resolve()
            except (NotImplementedError, ValueError) as error:
                raise CommandError(
                    "This cleanup command requires local filesystem media storage. "
                    "No database records were deleted."
                ) from error
            if not file_path.is_relative_to(media_root):
                raise CommandError(
                    "A demo attachment resolves outside MEDIA_ROOT. "
                    "No files or database records were deleted."
                )
            files_to_delete.append((attachment.file.storage, attachment.file.name))

        recorder = get_user_model().objects.filter(username="demo_seed_recorder").first()
        recorder_profile = (
            StaffProfile.objects.filter(user=recorder).first() if recorder else None
        )

        with transaction.atomic():
            RecordAuditEvent.objects.filter(patient_id__in=patient_ids).delete()
            demo_patients.delete()

            if recorder_profile and not Encounter.objects.filter(
                clinician=recorder_profile
            ).exists():
                recorder_profile.delete()

        deleted_files = 0
        for storage, name in files_to_delete:
            storage.delete(name)
            deleted_files += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {len(patient_ids)} demo patient(s) and their related "
                f"visits, medicines, lab results, and audit entries; "
                f"removed {deleted_files} associated upload(s). "
                "Non-demo patient records were not selected."
            )
        )
        if recorder and recorder_profile and not StaffProfile.objects.filter(
            pk=recorder_profile.pk
        ).exists():
            self.stdout.write(
                "The dedicated disabled demo_seed_recorder login remains disabled."
            )
