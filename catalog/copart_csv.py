"""Import Copart Sales Data CSV rows into the local catalog.

The aliases cover common spreadsheet labels and the demonstration CSV. Once an
authorized Copart export is available, extend the alias map to its exact headers.
"""
import csv
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import CopartImportRun, Vehicle

FIELD_LABELS = {
    "lot_number": "номер лота", "vin": "VIN", "year": "год", "engine_type": "тип двигателя",
    "engine_volume_l": "объём двигателя", "make": "марка", "model": "модель",
    "odometer_miles": "пробег", "primary_damage": "повреждение", "sale_date": "дата аукциона",
    "sale_location": "площадка", "current_bid_usd": "текущая ставка", "status": "статус",
    "lot_url": "ссылка на лот", "image_url": "ссылка на фото",
}

ALIASES = {
    "lot_number": {"lot number", "lot #", "lot", "lotnumber", "item number"},
    "vin": {"vin", "vehicle identification number"},
    "year": {"year", "model year"},
    "engine_type": {"engine type", "fuel type", "fuel"},
    "engine_volume_l": {"engine volume l", "engine displacement l", "displacement liters", "engine size l"},
    "make": {"make", "vehicle make"},
    "model": {"model", "vehicle model"},
    "odometer_miles": {"odometer", "odometer miles", "mileage", "miles"},
    "primary_damage": {"primary damage", "damage", "damage type"},
    "sale_date": {"sale date", "auction date", "sale time"},
    "sale_location": {"sale location", "yard name", "location", "facility"},
    "current_bid_usd": {"current bid", "current bid usd", "high bid", "bid"},
    "status": {"status", "sale status", "lot status"},
    "lot_url": {"lot url", "listing url", "vehicle url", "url"},
    "image_url": {"image url", "photo url", "thumbnail", "image"},
}


def normalize_header(value):
    return " ".join((value or "").replace("\ufeff", "").strip().lower().split())


def parse_int(value):
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    return int(digits) if digits else None


def parse_decimal(value):
    cleaned = (value or "").strip().replace("$", "").replace(",", "")
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def parse_datetime(value):
    raw = (value or "").strip()
    if not raw:
        return None
    for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%m/%d/%Y %I:%M %p", "%m/%d/%Y"):
        try:
            parsed = datetime.strptime(raw, pattern)
            return timezone.make_aware(parsed, timezone.get_current_timezone())
        except ValueError:
            continue
    return None


def map_headers(headers):
    normalized = {normalize_header(header): header for header in headers}
    mapping = {}
    for field, names in ALIASES.items():
        for alias in names:
            if alias in normalized:
                mapping[field] = normalized[alias]
                break
    return mapping


def _status(value):
    value = (value or "").strip().lower()
    if any(token in value for token in ("sold", "closed", "complete")):
        return Vehicle.Status.SOLD
    if any(token in value for token in ("live", "in progress", "on sale")):
        return Vehicle.Status.LIVE
    if any(token in value for token in ("unavailable", "cancelled", "canceled")):
        return Vehicle.Status.UNAVAILABLE
    return Vehicle.Status.UPCOMING


def _engine_type(value):
    value = (value or "").strip().lower()
    if "diesel" in value:
        return Vehicle.EngineType.DIESEL
    if "hybrid" in value:
        return Vehicle.EngineType.HYBRID
    if "electric" in value or value in {"ev", "bev"}:
        return Vehicle.EngineType.ELECTRIC
    if "gas" in value or "petrol" in value:
        return Vehicle.EngineType.GASOLINE
    return ""


def _open_reader(uploaded_file):
    """Return a streaming CSV reader and keep the uploaded file reusable."""
    uploaded_file.seek(0)
    text_file = io.TextIOWrapper(uploaded_file, encoding="utf-8-sig", newline="")
    reader = csv.DictReader(text_file)
    if not reader.fieldnames:
        text_file.detach()
        raise ValueError("CSV не содержит строки заголовков.")
    mapping = map_headers(reader.fieldnames)
    if "lot_number" not in mapping:
        text_file.detach()
        raise ValueError("Не найден обязательный столбец номера лота (Lot Number).")
    return text_file, reader, mapping


def _row_values(row, mapping):
    return {
        "vin": (row.get(mapping.get("vin", "")) or "").strip(),
        "year": parse_int(row.get(mapping.get("year", ""))),
        "engine_type": _engine_type(row.get(mapping.get("engine_type", ""))),
        "engine_volume_l": parse_decimal(row.get(mapping.get("engine_volume_l", ""))),
        "make": (row.get(mapping.get("make", "")) or "").strip(),
        "model": (row.get(mapping.get("model", "")) or "").strip(),
        "odometer_miles": parse_int(row.get(mapping.get("odometer_miles", ""))),
        "primary_damage": (row.get(mapping.get("primary_damage", "")) or "").strip(),
        "sale_date": parse_datetime(row.get(mapping.get("sale_date", ""))),
        "sale_location": (row.get(mapping.get("sale_location", "")) or "").strip(),
        "current_bid_usd": parse_decimal(row.get(mapping.get("current_bid_usd", ""))),
        "status": _status(row.get(mapping.get("status", ""))),
        "lot_url": (row.get(mapping.get("lot_url", "")) or "").strip(),
        "image_url": (row.get(mapping.get("image_url", "")) or "").strip(),
    }


def preview_copart_csv(uploaded_file, row_limit=100):
    """Read and validate a CSV without changing catalog data."""
    text_file, reader, mapping = _open_reader(uploaded_file)
    result = {"total": 0, "valid": 0, "skipped": 0, "errors": [], "error_count": 0, "rows": [],
              "matched_columns": [FIELD_LABELS.get(field, field) for field in mapping], "unmatched_columns": [header for header in reader.fieldnames if header not in mapping.values()]}
    seen = set()
    try:
        for line_number, row in enumerate(reader, start=2):
            result["total"] += 1
            lot_number = (row.get(mapping["lot_number"]) or "").strip()
            if not lot_number:
                _add_import_error(result, line_number, "Пустой номер лота.")
                continue
            if lot_number in seen:
                _add_import_error(result, line_number, f"Повтор номера лота {lot_number} в этом файле.", lot_number)
                continue
            seen.add(lot_number)
            result["valid"] += 1
            if len(result["rows"]) < row_limit:
                values = _row_values(row, mapping)
                result["rows"].append({"line": line_number, "lot_number": lot_number, "status_label": dict(Vehicle.Status.choices).get(values["status"], values["status"]), **values})
    finally:
        text_file.detach()

    visible_lots = [row["lot_number"] for row in result["rows"]]
    existing = set(Vehicle.objects.filter(lot_number__in=visible_lots).values_list("lot_number", flat=True))
    for row in result["rows"]:
        row["action"] = "Обновится" if row["lot_number"] in existing else "Добавится"
    return result


def _add_import_error(result, line_number, error, lot_number=""):
    result["skipped"] += 1
    result["error_count"] += 1
    if len(result["errors"]) < 500:
        result["errors"].append({"line": line_number, "lot_number": lot_number, "error": error})


def import_copart_csv(uploaded_file, filename=None):
    """Upsert valid lots by lot number and persist a summary of the import."""
    text_file, reader, mapping = _open_reader(uploaded_file)
    result = {"total": 0, "created": 0, "updated": 0, "skipped": 0, "errors": [], "error_count": 0}
    seen = set()
    try:
        with transaction.atomic():
            for line_number, row in enumerate(reader, start=2):
                result["total"] += 1
                lot_number = (row.get(mapping["lot_number"]) or "").strip()
                if not lot_number:
                    _add_import_error(result, line_number, "Пустой номер лота.")
                    continue
                if lot_number in seen:
                    _add_import_error(result, line_number, f"Повтор номера лота {lot_number} в этом файле.", lot_number)
                    continue
                seen.add(lot_number)
                values = _row_values(row, mapping)
                _, created = Vehicle.objects.update_or_create(lot_number=lot_number, defaults=values)
                result["created" if created else "updated"] += 1

            CopartImportRun.objects.create(
                filename=filename or getattr(uploaded_file, "name", "copart.csv"),
                total_rows=result["total"], created_count=result["created"],
                updated_count=result["updated"], skipped_count=result["skipped"], errors=result["errors"],
            )
    finally:
        text_file.detach()
    return result
