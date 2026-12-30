import random
import struct
import zlib
from calendar import monthrange
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from records.models import (
    ClinicBranch,
    Encounter,
    LabAttachment,
    LabResult,
    Medication,
    Patient,
    StaffProfile,
)

FIRST_NAMES = (
    "Aung",
    "Hnin",
    "Kyaw",
    "May",
    "Thiri",
    "Min",
    "Ei",
    "Zaw",
    "Su",
    "Nandar",
    "Myo",
    "Khin",
    "Aye",
    "Sai",
    "Thant",
    "Mya",
    "Nyein",
    "Pyae",
    "Wai",
    "Yadanar",
)

LAST_NAMES = (
    "Min",
    "Aye",
    "Hla",
    "Win",
    "Oo",
    "Tun",
    "Zin",
    "Moe",
    "Htet",
    "Phyu",
    "Thet",
    "Naing",
    "Kyaw",
    "Lin",
    "Soe",
    "Thant",
    "Mon",
    "Nwe",
    "Htun",
    "Myint",
)

SAMPLE_CASES = (
    {
        "assessment": "Sample condition: raised blood pressure (fictional record).",
        "complaints": "Sample complaint: occasional headache. Fictional example only.",
        "findings": "Sample finding: placeholder observations; no real examination.",
        "treatment": "DEMO ONLY: fictional lifestyle-counseling example; no treatment recommendation.",
        "plan": "Sample plan: fictional follow-up entry; clinician review required.",
        "next_check": True,
    },
    {
        "assessment": "Sample condition: type 2 diabetes follow-up (fictional record).",
        "complaints": "Sample complaint: increased thirst. Fictional example only.",
        "findings": "Sample finding: placeholder glucose review; not a real result.",
        "treatment": "DEMO ONLY: fictional follow-up-note example; no medicine recommendation.",
        "plan": "Sample plan: fictional repeat test reminder; not clinical advice.",
        "next_check": True,
    },
    {
        "assessment": "Sample condition: iron-deficiency anemia review (fictional record).",
        "complaints": "Sample complaint: tiredness. Fictional example only.",
        "findings": "Sample finding: placeholder blood count review; no real examination.",
        "treatment": "DEMO ONLY: fictional nutrition-discussion example; no supplement recommendation.",
        "plan": "Sample plan: fictional follow-up entry; clinician review required.",
        "next_check": True,
    },
    {
        "assessment": "Sample condition: asthma review (fictional record).",
        "complaints": "Sample complaint: intermittent cough. Fictional example only.",
        "findings": "Sample finding: placeholder respiratory review; no real examination.",
        "treatment": "DEMO ONLY: fictional symptom-review example; no inhaler recommendation.",
        "plan": "Sample plan: fictional check-in reminder; not clinical advice.",
        "next_check": False,
    },
    {
        "assessment": "Sample condition: gastritis review (fictional record).",
        "complaints": "Sample complaint: occasional stomach discomfort. Fictional example only.",
        "findings": "Sample finding: placeholder history review; no real examination.",
        "treatment": "DEMO ONLY: fictional diet-history example; no medicine recommendation.",
        "plan": "Sample plan: fictional follow-up entry; clinician review required.",
        "next_check": False,
    },
    {
        "assessment": "Sample condition: seasonal respiratory infection (fictional record).",
        "complaints": "Sample complaint: sore throat. Fictional example only.",
        "findings": "Sample finding: placeholder observations; no real examination.",
        "treatment": "DEMO ONLY: fictional supportive-care note; no medicine recommendation.",
        "plan": "Sample plan: fictional follow-up entry; clinician review required.",
        "next_check": False,
    },
    {
        "assessment": "Sample condition: uncomplicated skin irritation (fictional record).",
        "complaints": "Sample complaint: itchy skin for several days. Fictional example only.",
        "findings": "Sample finding: placeholder skin-history review; not a real examination.",
        "treatment": "DEMO ONLY: fictional skin-care discussion; no topical product recommended.",
        "plan": "Sample plan: fictional check-in reminder; not clinical advice.",
        "next_check": True,
    },
    {
        "assessment": "Sample condition: recurring knee discomfort (fictional record).",
        "complaints": "Sample complaint: knee discomfort when walking. Fictional example only.",
        "findings": "Sample finding: placeholder joint-history review; no real examination.",
        "treatment": "DEMO ONLY: fictional mobility-discussion entry; no treatment recommended.",
        "plan": "Sample plan: fictional review reminder; clinician review required.",
        "next_check": True,
    },
)

SAMPLE_TESTS = (
    ("Sample hemoglobin", "DEMO VALUE", "DEMO UNIT"),
    ("Sample glucose", "DEMO VALUE", "DEMO UNIT"),
    ("Sample kidney panel", "DEMO VALUE", "DEMO UNIT"),
    ("Sample lipid panel", "DEMO VALUE", "DEMO UNIT"),
)

FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01111", "10000", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "11001", "10101", "10011", "10011", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "10000", "11110", "00001", "00001", "11110"),
    "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def demo_report_png(title, lines):
    width, height = 1000, 700
    white = bytes((255, 255, 255))
    pixels = bytearray(white * width * height)

    def rectangle(x, y, rect_width, rect_height, color):
        row = bytes(color) * rect_width
        for current_y in range(max(0, y), min(height, y + rect_height)):
            start = (current_y * width + max(0, x)) * 3
            pixels[start : start + len(row)] = row

    def text(x, y, value, color, scale=3):
        current_x = x
        for character in value.upper():
            glyph = FONT.get(character, FONT[" "])
            for row_index, row in enumerate(glyph):
                for column_index, active in enumerate(row):
                    if active == "1":
                        rectangle(
                            current_x + column_index * scale,
                            y + row_index * scale,
                            scale,
                            scale,
                            color,
                        )
            current_x += 6 * scale

    navy = (35, 60, 83)
    red = (174, 43, 43)
    pale_blue = (235, 243, 248)
    grey = (118, 132, 143)
    rectangle(30, 30, 940, 640, navy)
    rectangle(36, 36, 928, 628, white)
    text(70, 62, "DEMO ONLY - FICTIONAL DOCUMENT", red, 4)
    text(70, 126, "CHARITY CLINIC - SAMPLE REPORT", navy, 3)
    text(70, 174, title, navy, 4)
    rectangle(70, 220, 860, 3, pale_blue)
    text(70, 250, "SIMULATED TRAINING DOCUMENT - NOT A REAL TEST OR SCAN", red, 2)
    y = 330
    for line in lines:
        rectangle(70, y - 12, 860, 50, pale_blue)
        text(92, y, line, navy, 3)
        y += 76
    text(70, 610, "NO CLINICAL MEASUREMENTS - NO DIAGNOSTIC IMAGE", grey, 2)

    def chunk(kind, data):
        payload = kind + data
        return (
            struct.pack(">I", len(data))
            + payload
            + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)
        )

    scanlines = bytearray()
    stride = width * 3
    for y in range(height):
        scanlines.append(0)
        start = y * stride
        scanlines.extend(pixels[start : start + stride])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(scanlines), level=9))
        + chunk(b"IEND", b"")
    )


def demo_report_pdf():
    lines = (
        "DEMO ONLY - FICTIONAL TRAINING REPORT",
        "NO CLINICAL RESULT OR DIAGNOSTIC IMAGE",
        "SAMPLE BLOOD REPORT: all values are DEMO VALUE.",
        "SAMPLE RADIOLOGY REPORT: no scan is included.",
        "This document must not be used for medical decisions.",
    )
    commands = ["BT", "/F1 22 Tf", "60 740 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.extend(("0 -48 Td", "/F1 14 Tf"))
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append(f"({escaped}) Tj")
    commands.append("ET")
    content = "\n".join(commands).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode())
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def sample_birth_date(today, rng):
    year = today.year - rng.randint(8, 78)
    month = rng.randint(1, 12)
    day = rng.randint(1, monthrange(year, month)[1])
    return date(year, month, day)


def shift_months(day, offset):
    month_index = day.year * 12 + day.month - 1 + offset
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


class Command(BaseCommand):
    help = (
        "Create clearly labeled fictional patient records for a demo. "
        "Does not overwrite existing data."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--count",
            type=int,
            default=120,
            help="Total number of demo patients to ensure exist (default: 120).",
        )
        parser.add_argument(
            "--with-sample-files",
            action="store_true",
            help="Attach a synthetic PNG lab sheet, radiology report sheet, and PDF.",
        )

    def handle(self, *args, **options):
        count = options["count"]
        if count < 1 or count > 5000:
            raise CommandError("--count must be between 1 and 5000.")

        rng = random.Random(20261225)
        today = timezone.localdate()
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
                    "The reserved demo_seed_recorder account is active. "
                    "Refusing to use it for seeded data."
                )

            profile, _ = StaffProfile.objects.get_or_create(
                user=recorder,
                defaults={
                    "display_name": "Sample Doctor (DEMO DATA)",
                    "role": StaffProfile.Role.DOCTOR,
                    "active": False,
                },
            )
            if profile.active:
                raise CommandError(
                    "The demo recorder profile is active. Refusing to use it."
                )

            created_count = 0
            created_history_count = 0
            branches = list(ClinicBranch.values)
            for index in range(1, count + 1):
                demo_email = f"demo-patient-{index}@example.invalid"
                patient_branch = ClinicBranch.MYOMA
                patient = Patient.objects.filter(email=demo_email).first()
                created = patient is None
                if created:
                    patient = Patient.objects.create(
                        first_name=FIRST_NAMES[(index - 1) % len(FIRST_NAMES)],
                        last_name=LAST_NAMES[
                            ((index - 1) // len(FIRST_NAMES) + index - 1)
                            % len(LAST_NAMES)
                        ],
                        branch=patient_branch,
                        date_of_birth=sample_birth_date(today, rng),
                        father_name=(
                            f"{FIRST_NAMES[(index + 6) % len(FIRST_NAMES)]} "
                            f"{LAST_NAMES[(index + 9) % len(LAST_NAMES)]} "
                            "(fictional)"
                        ),
                        sex=rng.choice(Patient.Sex.values),
                        phone="DEMO-NOT-A-REAL-PHONE",
                        email=demo_email,
                        address="Fictional demo address — not a real patient.",
                        emergency_contact="Fictional demo contact — not a real person.",
                        notes=(
                            "DEMO DATA ONLY. Entirely fictional training record; "
                            "not a real person or clinical recommendation."
                        ),
                        is_demo=True,
                        created_by=recorder,
                        updated_by=recorder,
                    )

                if not created:
                    if not patient.is_demo:
                        raise CommandError(
                            f"Reserved demo email {demo_email} already belongs to a "
                            "patient not marked demo. "
                            "No existing patient was changed."
                        )
                if not patient.branch:
                    patient.branch = patient_branch
                    patient.save(update_fields=["branch"])
                patient.encounters.filter(branch="").update(branch=patient.branch)

                if not patient.encounters.exists():
                    case = SAMPLE_CASES[(index - 1) % len(SAMPLE_CASES)]
                    visit_date = today - timedelta(days=rng.randint(0, 365))
                    encounter = Encounter.objects.create(
                        patient=patient,
                        visit_date=visit_date,
                        branch=patient_branch,
                        clinician=profile,
                        created_by=recorder,
                        updated_by=recorder,
                        complaints=case["complaints"],
                        findings=case["findings"],
                        assessment=case["assessment"],
                        treatment_changes=case["treatment"],
                        plan=case["plan"],
                        next_lab_check=(
                            today + timedelta(days=rng.randint(14, 90))
                            if case["next_check"]
                            else None
                        ),
                    )
                    for medicine_index in range(1, 3):
                        Medication.objects.create(
                            encounter=encounter,
                            name=f"Sample medicine {medicine_index} (DEMO ONLY)",
                            dose="Fictional dose — not for use",
                            route="Sample route",
                            frequency="Sample schedule",
                            duration="Sample duration",
                            instructions="Fictional example; not a real prescription.",
                        )

                    for test_name, value, unit in SAMPLE_TESTS:
                        LabResult.objects.create(
                            patient=patient,
                            collected_at=visit_date,
                            test_name=test_name,
                            value=value,
                            unit=unit,
                            reference_range="DEMO ONLY — not a clinical range",
                        )
                    created_count += 1

                original_visits = patient.encounters.exclude(
                    complaints__startswith="DEMO HISTORY VISIT "
                )
                anchor_visit = original_visits.order_by("-visit_date", "-id").first()
                if anchor_visit is None:
                    anchor_visit = patient.encounters.order_by(
                        "-visit_date", "-id"
                    ).first()
                history_count = 2 + (index % 2)
                existing_history = set(
                    patient.encounters.filter(
                        complaints__startswith="DEMO HISTORY VISIT "
                    ).values_list("complaints", flat=True)
                )
                for visit_number in range(1, history_count + 1):
                    marker = f"DEMO HISTORY VISIT {visit_number} — FICTIONAL."
                    if any(note.startswith(marker) for note in existing_history):
                        continue
                    case = SAMPLE_CASES[
                        (index + visit_number - 1) % len(SAMPLE_CASES)
                    ]
                    visit_date = shift_months(
                        anchor_visit.visit_date, -visit_number
                    )
                    historical_visit = Encounter.objects.create(
                        patient=patient,
                        visit_date=visit_date,
                        branch=branches[
                            (index + visit_number - 1) % len(branches)
                        ],
                        clinician=profile,
                        created_by=recorder,
                        updated_by=recorder,
                        complaints=f"{marker} {case['complaints']}",
                        findings=case["findings"],
                        assessment=case["assessment"],
                        treatment_changes=case["treatment"],
                        plan=case["plan"],
                        next_lab_check=(
                            shift_months(visit_date, 1)
                            if case["next_check"]
                            else None
                        ),
                    )
                    Medication.objects.create(
                        encounter=historical_visit,
                        name="Fictional sample item (DEMO ONLY)",
                        dose="No actual dose — sample data",
                        route="Training example only",
                        frequency="Not a prescription",
                        duration="Demo entry",
                        instructions="Not for patient care or clinical use.",
                    )
                    created_history_count += 1

            if options["with_sample_files"]:
                sample_patient = Patient.objects.get(
                    email="demo-patient-1@example.invalid", is_demo=True
                )
                sample_files = (
                    (
                        "DEMO_BLOOD_TEST_REPORT.png",
                        demo_report_png(
                            "SAMPLE BLOOD TEST",
                            (
                                "HEMATOLOGY VALUE: DEMO ONLY",
                                "CHEMISTRY VALUE: DEMO ONLY",
                                "REFERENCE RANGE: DEMO ONLY",
                            ),
                        ),
                    ),
                    (
                        "DEMO_RADIOLOGY_REPORT.png",
                        demo_report_png(
                            "SAMPLE RADIOLOGY REPORT",
                            (
                                "SIMULATED REPORT SHEET - NOT AN X RAY",
                                "NO PATIENT IMAGE OR FINDING IS SHOWN",
                                "RADIOLOGIST REPORT: DEMO PLACEHOLDER",
                            ),
                        ),
                    ),
                    ("DEMO_SAMPLE_REPORT.pdf", demo_report_pdf()),
                )
                for filename, content in sample_files:
                    LabAttachment.objects.get_or_create(
                        patient=sample_patient,
                        original_name=filename,
                        defaults={"file": ContentFile(content, name=filename)},
                    )

        total_demo = Patient.objects.filter(is_demo=True).count()
        total_encounters = Encounter.objects.filter(patient__is_demo=True).count()
        total_medicines = Medication.objects.filter(
            encounter__patient__is_demo=True
        ).count()
        total_lab_results = LabResult.objects.filter(patient__is_demo=True).count()
        total_attachments = LabAttachment.objects.filter(
            patient__is_demo=True
        ).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete: {created_count} patient(s) created, "
                f"{created_history_count} monthly history visit(s) added this run. "
                f"Totals: {total_demo} patients, {total_encounters} visits, "
                f"{total_medicines} medicine rows, {total_lab_results} lab rows, "
                f"{total_attachments} attachments. "
                "These records are fictional and visibly marked DEMO."
            )
        )
