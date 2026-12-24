import csv
import io
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


REQUIRED_COLUMNS = {"test_name", "value"}
OPTIONAL_COLUMNS = {"unit", "reference_range", "collected_at"}
MAX_ROWS = 1000


class LabImportError(ValueError):
    pass


def parse_lab_file(uploaded_file):
    extension = Path(uploaded_file.name).suffix.lower()
    if extension not in {".csv", ".xlsx"}:
        raise LabImportError("Only .csv and .xlsx files can be imported as lab tables.")

    try:
        if extension == ".csv":
            uploaded_file.seek(0)
            text = uploaded_file.read().decode("utf-8-sig")
            reader = csv.reader(io.StringIO(text))
            rows = []
            for row in reader:
                if len(rows) > MAX_ROWS:
                    raise LabImportError(
                        f"Spreadsheets may contain at most {MAX_ROWS} result rows."
                    )
                rows.append(row)
        else:
            uploaded_file.seek(0)
            workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
            try:
                iterator = workbook.active.iter_rows(
                    values_only=True, max_col=50, max_row=MAX_ROWS + 2
                )
                rows = list(iterator)
            finally:
                workbook.close()
            if len(rows) > MAX_ROWS + 1:
                raise LabImportError(
                    f"Spreadsheets may contain at most {MAX_ROWS} result rows."
                )
    except (BadZipFile, InvalidFileException, OSError, UnicodeDecodeError) as error:
        raise LabImportError("The uploaded spreadsheet could not be read.") from error

    if not rows:
        raise LabImportError("The spreadsheet is empty.")

    headers = [
        str(value).strip().lower() if value is not None else ""
        for value in rows[0]
    ]
    positions = {name: index for index, name in enumerate(headers) if name}
    missing = REQUIRED_COLUMNS - positions.keys()
    if missing:
        raise LabImportError(
            "Missing required column(s): " + ", ".join(sorted(missing))
        )
    if len(rows) - 1 > MAX_ROWS:
        raise LabImportError(f"Spreadsheets may contain at most {MAX_ROWS} result rows.")

    results = []
    for line_number, row in enumerate(rows[1:], start=2):
        def cell(column):
            index = positions.get(column)
            return row[index] if index is not None and index < len(row) else None

        test_name = str(cell("test_name") or "").strip()
        value = str(cell("value") or "").strip()
        if not test_name and not value:
            continue
        if not test_name or not value:
            raise LabImportError(
                f"Row {line_number} must include both test_name and value."
            )

        collected_value = cell("collected_at")
        if isinstance(collected_value, datetime):
            collected_at = collected_value.date()
        elif isinstance(collected_value, date):
            collected_at = collected_value
        elif collected_value:
            try:
                collected_at = date.fromisoformat(str(collected_value).strip())
            except ValueError as error:
                raise LabImportError(
                    f"Row {line_number} has an invalid collected_at date; use YYYY-MM-DD."
                ) from error
        else:
            collected_at = None

        results.append(
            {
                "test_name": test_name[:160],
                "value": value[:100],
                "unit": str(cell("unit") or "").strip()[:60],
                "reference_range": str(cell("reference_range") or "").strip()[:100],
                "collected_at": collected_at,
            }
        )

    if not results:
        raise LabImportError("No lab result rows were found.")
    return results
