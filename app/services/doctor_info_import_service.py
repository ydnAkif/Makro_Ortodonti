"""Doktor fatura bilgileri: başlık tanıma, salt okunur önizleme, atomik onay."""

import hashlib
import io
import json
import re

from openpyxl import load_workbook

from app.extensions import db
from app.models.models import Party, PartyType
from app.services.search_service import tr_fold

ALIASES = {
    "id": ("id", "doktor id", "hekim id"),
    "name": ("doktor", "hekim", "ad soyad", "doktor adi", "hekim adi", "isim"),
    "email": ("eposta", "e posta", "email", "e mail"),
    "tax_id": ("tckn", "vkn", "tckn vkn", "vergi no", "vergi numarasi", "tc kimlik no"),
    "tax_office": ("vergi dairesi",),
    "billing_title": ("fatura unvani", "fatura unvan", "unvan", "resmi unvan"),
}
FIELDS = ("email", "tax_id", "tax_office", "billing_title")


def _fold(value) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", tr_fold(str(value or ""))).split())


def build_info_plan(content: bytes) -> dict:
    doctors = list(db.session.scalars(db.select(Party).where(Party.party_type == PartyType.DENTIST)))
    by_id = {p.id: p for p in doctors}
    by_name: dict[str, list[Party]] = {}
    for doctor in doctors:
        by_name.setdefault(_fold(doctor.name), []).append(doctor)
    rows, errors, seen = [], [], set()
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    recognized = False
    try:
        for sheet in workbook:
            columns = None
            for number, cells in enumerate(sheet.iter_rows(values_only=True), 1):
                if number > 5000:
                    errors.append(f"{sheet.title}: en fazla 5000 satır desteklenir.")
                    break
                if columns is None:
                    headers = {_fold(v): i for i, v in enumerate(cells) if v is not None}
                    found = {
                        key: headers[alias] for key, aliases in ALIASES.items() for alias in aliases if alias in headers
                    }
                    if ("id" in found or "name" in found) and any(key in found for key in FIELDS):
                        columns = found
                        recognized = True
                    elif number >= 10:
                        break
                    continue
                if not any(v is not None for v in cells):
                    continue
                label = f"{sheet.title} · {number}"

                def value(key):
                    index = columns.get(key)
                    return str(cells[index]).strip() if index is not None and cells[index] is not None else ""

                matches = [by_id[int(value("id"))]] if value("id").isdigit() and int(value("id")) in by_id else []
                if not value("id"):
                    matches = by_name.get(_fold(value("name")), [])
                if len(matches) != 1:
                    errors.append(f"{label}: doktor tekil olarak bulunamadı; Doktor ID kullanın.")
                    continue
                doctor = matches[0]
                if doctor.id in seen:
                    errors.append(f"{label}: aynı doktor dosyada birden fazla kez var.")
                    continue
                seen.add(doctor.id)
                changes = {key: value(key) for key in FIELDS if value(key)}
                bad = any(v.startswith(("=", "+", "-", "@")) for v in changes.values())
                email = changes.get("email", "")
                tax = changes.get("tax_id", "")
                if (
                    bad
                    or (email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email))
                    or (tax and (not tax.isdigit() or len(tax) not in (10, 11)))
                    or any(len(v) > (100 if k == "tax_office" else 200) for k, v in changes.items())
                ):
                    errors.append(f"{label}: e-posta, TCKN/VKN, alan uzunluğu veya formül içeriği geçersiz.")
                    continue
                before = {key: getattr(doctor, key) for key in changes}
                rows.append(
                    {"party_id": doctor.id, "name": doctor.name, "changes": changes, "before": before, "row": label}
                )
    finally:
        workbook.close()
    if not recognized:
        errors.append("Doktor ve bilgi sütunları tanınmadı. Şablondaki başlıkları kullanın.")
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {"rows": rows, "errors": errors, "digest": digest}


def apply_info_plan(plan: dict, expected_digest: str) -> int:
    if plan["errors"] or not plan["rows"]:
        raise ValueError("Hatalı veya boş önizleme onaylanamaz.")
    if plan["digest"] != expected_digest:
        raise ValueError("Doktor bilgileri önizlemeden sonra değişti; dosyayı yeniden önizleyin.")
    for row in plan["rows"]:
        doctor = db.session.get(Party, row["party_id"])
        for key, value in row["changes"].items():
            setattr(doctor, key, value)
    db.session.commit()
    return len(plan["rows"])
