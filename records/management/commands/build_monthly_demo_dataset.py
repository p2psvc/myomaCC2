import csv
import random
import zipfile
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from records.management.commands.seed_demo_data import demo_report_pdf, demo_report_png
from records.models import ClinicBranch


SAFETY_NOTICE = (
    "FICTIONAL DEMO DATA ONLY — not a real patient, medical record, test result, "
    "diagnostic image, treatment recommendation, or prescription."
)
MONTHS = (9, 10, 11, 12)
SENIOR_TEACHERS = (
    ("U Aung", "Myint", "M"),
    ("Daw Khin", "Mya", "F"),
    ("U Hla", "Tun", "M"),
    ("Daw Mya", "Win", "F"),
    ("U Kyaw", "Zaw", "M"),
    ("Daw San", "San", "F"),
    ("U Tin", "Oo", "M"),
    ("Daw Htay", "Htay", "F"),
    ("U Thein", "Aung", "M"),
    ("Daw Nu", "Nu", "F"),
    ("U Ba", "Hla", "M"),
    ("Daw Aye", "Aye", "F"),
    ("U Maung", "Maung", "M"),
    ("Daw Kyi", "Kyi", "F"),
    ("U Than", "Tun", "M"),
    ("Daw Hnin", "Yi", "F"),
    ("U Soe", "Win", "M"),
    ("Daw May", "Oo", "F"),
    ("U Min", "Lwin", "M"),
    ("Daw Mya", "Mya", "F"),
    ("U Kyaw", "Myint", "M"),
    ("Daw Thet", "Thet", "F"),
    ("U Sein", "Win", "M"),
    ("Daw Khin", "Hla", "F"),
    ("U Tun", "Aung", "M"),
    ("Daw Nwe", "Nwe", "F"),
    ("U Zaw", "Min", "M"),
    ("Daw Thida", "Oo", "F"),
    ("U Myint", "Thein", "M"),
    ("Daw Yee", "Yee", "F"),
)
CASES = (
    ("blood pressure follow-up", "occasional head pressure and requests a routine review", "fictional home-monitoring discussion; no verified readings supplied"),
    ("glucose follow-up", "requests review of a prior fictional glucose-monitoring plan", "fictional food and activity diary reviewed; no real measurements"),
    ("respiratory symptom follow-up", "reports an intermittent dry cough that is improving", "fictional symptom timeline reviewed; no real examination or oxygen measurement"),
    ("joint comfort follow-up", "reports knee stiffness after longer walks", "fictional activity history reviewed; no examination or imaging"),
    ("digestive comfort follow-up", "reports occasional upper-abdominal discomfort after meals", "fictional symptom diary reviewed; no examination or diagnostic work-up"),
    ("fatigue follow-up", "reports tiredness during a busy work period", "fictional sleep and daily-routine history reviewed; no real blood test"),
    ("skin concern follow-up", "reports a small area of intermittent skin irritation", "fictional symptom history reviewed; no skin examination or image"),
    ("wellness review", "attends for a general follow-up and has no new concern in this fictional scenario", "fictional routine history reviewed; no real physical examination"),
    ("headache follow-up", "reports occasional mild headaches during the past month", "fictional timing and hydration history reviewed; no neurologic examination"),
    ("blood count follow-up", "asks to review a prior fictional blood-count example", "fictional activity and nutrition history reviewed; no real laboratory sample"),
)
LAB_PANEL = (
    ("DEMO Hemoglobin", "g/dL", 11.0, 15.2, 1),
    ("DEMO White blood cells", "10^9/L", 4.2, 8.9, 1),
    ("DEMO Platelets", "10^9/L", 175, 315, 0),
    ("DEMO Glucose", "mmol/L", 4.8, 7.6, 1),
    ("DEMO Creatinine", "mg/dL", 0.6, 1.1, 1),
)


def first_sunday(year, month):
    day = date(year, month, 1)
    return date(year, month, 1 + (6 - day.weekday()) % 7)


def demo_vitals(rng):
    systolic = rng.randint(108, 156)
    diastolic = rng.randint(58, min(92, systolic - 20))
    return {
        "weight_kg": f"{rng.uniform(44, 84):.1f}",
        "height_cm": f"{rng.uniform(145, 178):.1f}",
        "systolic_bp": str(systolic),
        "diastolic_bp": str(diastolic),
        "pulse_rate": str(rng.randint(58, 98)),
        "temperature_c": f"{rng.uniform(36.0, 37.4):.1f}",
        "respiratory_rate": str(rng.randint(12, 21)),
        "oxygen_saturation": f"{rng.uniform(94, 100):.1f}",
    }


def write_csv(path, fieldnames, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


class Command(BaseCommand):
    help = "Build a labeled, fictional 30-patient CSV demo dataset for Sep-Dec 2026."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output-folder",
            default="monthly_demo_dataset_2026_q4_senior_teachers_v1_2_4",
            help="New folder to create for the CSV files and placeholder reports.",
        )

    def handle(self, *args, **options):
        folder = Path(options["output_folder"]).resolve()
        archive = folder.with_suffix(".zip")
        if archive.exists():
            raise CommandError(
                f"{archive} already exists. Choose a different output folder "
                "to avoid overwriting the archive."
            )
        if folder.exists() and any(folder.iterdir()):
            raise CommandError(
                f"{folder} is not empty. Choose a new output folder; "
                "existing files were not changed."
            )
        folder.mkdir(parents=True, exist_ok=True)
        report_folder = folder / "attachments"
        report_folder.mkdir(exist_ok=True)

        rng = random.Random(20261225)
        patients = []
        visits = []
        medications = []
        labs = []
        attachments = []

        for index, (first_name, last_name, sex) in enumerate(SENIOR_TEACHERS, start=1):
            patient_ref = f"MONTHLY-DEMO-2026-{index:03d}"
            birth_year = 1942 + (index * 7) % 18
            birth_month = (index * 5) % 12 + 1
            birth_day = min((index * 11) % 28 + 1, 28)
            patients.append(
                {
                    "dataset_notice": SAFETY_NOTICE,
                    "demo_ref": patient_ref,
                    "first_name": first_name,
                    "last_name": last_name,
                    "branch": ClinicBranch.MYOMA,
                    "date_of_birth": date(birth_year, birth_month, birth_day).isoformat(),
                    "father_name": f"Fictional guardian {index:02d}",
                    "sex": sex,
                    "phone": f"DEMO-NOT-A-PHONE-{index:03d}",
                    "email": f"monthly-demo-2026-{index:03d}@example.invalid",
                    "address": f"Fictional demo township {((index - 1) % 12) + 1:02d}",
                    "emergency_contact": f"Fictional contact {index:02d}",
                    "notes": (
                        "FICTIONAL DEMO ONLY. Retired Myanmar school teacher and "
                        f"pensioner; age over 65 for every sample visit. {SAFETY_NOTICE}"
                    ),
                    **demo_vitals(rng),
                }
            )

            case_name, complaint, finding = CASES[(index - 1) % len(CASES)]
            for month_index, month in enumerate(MONTHS, start=1):
                visit_ref = f"{patient_ref}-V{month:02d}"
                visit_date = first_sunday(2026, month)
                next_visit = (
                    first_sunday(2026, MONTHS[month_index])
                    if month_index < len(MONTHS)
                    else first_sunday(2027, 1)
                )
                visits.append(
                    {
                        "dataset_notice": SAFETY_NOTICE,
                        "demo_ref": patient_ref,
                        "visit_ref": visit_ref,
                        "visit_date": visit_date.isoformat(),
                        "branch": ClinicBranch.MYOMA,
                        "complaints": f"FICTIONAL DEMO — {complaint}. No actual patient was interviewed.",
                        "findings": f"FICTIONAL DEMO — {finding}. No real observations were taken.",
                        "assessment": f"FICTIONAL DEMO CATEGORY: {case_name}; not a diagnosis.",
                        "treatment_changes": (
                            "DEMO ONLY — example documentation of reviewing the prior plan, "
                            "answering questions, and recording a follow-up discussion. "
                            "No actual treatment recommendation."
                        ),
                        "plan": (
                            f"FICTIONAL DEMO — example return date {next_visit.isoformat()}. "
                            "Not a clinical instruction."
                        ),
                        "next_lab_check": next_visit.isoformat() if month_index in (2, 4) else "",
                        **demo_vitals(rng),
                    }
                )

                for line_number in (1, 2):
                    medications.append(
                        {
                            "dataset_notice": SAFETY_NOTICE,
                            "visit_ref": visit_ref,
                            "line_number": line_number,
                            "name": f"Fictional training item {('A', 'B')[(line_number - 1 + month_index) % 2]}",
                            "dose": "DEMO ONLY — no dose specified",
                            "route": "Training placeholder only",
                            "frequency": "Training placeholder only",
                            "duration": "Training placeholder only",
                            "instructions": "NOT A PRESCRIPTION. Do not dispense; no real medicine is specified.",
                        }
                    )

                for test_name, unit, low, high, decimals in LAB_PANEL:
                    value = round(rng.uniform(low, high), decimals)
                    labs.append(
                        {
                            "dataset_notice": SAFETY_NOTICE,
                            "demo_ref": patient_ref,
                            "collected_at": visit_date.isoformat(),
                            "test_name": test_name,
                            "value": value,
                            "unit": unit,
                            "reference_range": "FICTIONAL DEMO — not a clinical reference range",
                        }
                    )

        write_csv(
            folder / "patients.csv",
            list(patients[0]),
            patients,
        )
        write_csv(folder / "visits.csv", list(visits[0]), visits)
        write_csv(folder / "medications.csv", list(medications[0]), medications)
        write_csv(folder / "lab_results.csv", list(labs[0]), labs)

        report_specs = (
            (
                "DEMO_SIMULATED_ECG_REPORT.png",
                "SIMULATED ECG LAYOUT",
                (
                    "FICTIONAL GRID MOCKUP ONLY",
                    "NO ELECTRICAL SIGNAL WAS RECORDED",
                    "NOT AN ECG TRACE OR INTERPRETATION",
                ),
                "Simulated ECG layout; no waveform or diagnostic tracing.",
            ),
            (
                "DEMO_XRAY_PLACEHOLDER.png",
                "X-RAY PLACEHOLDER",
                (
                    "NO RADIOGRAPH OR BODY IMAGE INCLUDED",
                    "TEXT-ONLY FICTIONAL REPORT SHEET",
                    "NO FINDING OR INTERPRETATION",
                ),
                "Text-only X-ray report placeholder; no radiograph or finding.",
            ),
            (
                "DEMO_BLOOD_TEST_REPORT.png",
                "BLOOD TEST DEMO",
                (
                    "ALL VALUES ARE FICTIONAL",
                    "NOT A LAB REPORT OR CLINICAL RESULT",
                    "SEE LAB CSV - TRAINING DATA ONLY",
                ),
                "Fictional blood-test report sheet; numbers are not clinical results.",
            ),
        )
        for filename, title, lines, note in report_specs:
            (report_folder / filename).write_bytes(demo_report_png(title, lines))
            attachments.append(
                {
                    "dataset_notice": SAFETY_NOTICE,
                    "demo_ref": patients[0]["demo_ref"],
                    "file_path": f"attachments/{filename}",
                    "file_name": filename,
                    "note": note,
                }
            )
        pdf_name = "DEMO_FICTIONAL_LAB_SUMMARY.pdf"
        (report_folder / pdf_name).write_bytes(demo_report_pdf())
        attachments.append(
            {
                "dataset_notice": SAFETY_NOTICE,
                "demo_ref": patients[0]["demo_ref"],
                "file_path": f"attachments/{pdf_name}",
                "file_name": pdf_name,
                "note": "Fictional summary sheet; not a report or medical result.",
            }
        )
        write_csv(
            folder / "attachments.csv",
            list(attachments[0]),
            attachments,
        )
        (folder / "DATASET_NOTICE.txt").write_text(
            f"{SAFETY_NOTICE}\n\n"
            "The 30 charts and 120 dated encounters are invented solely to test "
            "software display/import functions. All lab values are fabricated. "
            "Medicine rows are deliberately non-prescriptive placeholders. "
            "The ECG and X-ray attachments are not diagnostic images.\n",
            encoding="utf-8",
        )

        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(folder))

        self.stdout.write(
            self.style.SUCCESS(
                f"Created fictional dataset: 30 patients, 120 first-Sunday visits, "
                f"{len(medications)} medication placeholders, {len(labs)} lab rows, "
                f"and {len(attachments)} non-diagnostic sample reports.\n"
                f"CSV/files: {folder}\nZIP bundle: {archive}"
            )
        )
