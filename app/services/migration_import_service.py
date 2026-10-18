"""Geçiş aktarımı: sahibin Excel'inden iş emirleri ve devreden (açılış) borçları.

Sütunlar sıraya göre değil başlık adına göre bulunur; her sayfa ayrı okunur.
Önce plan çıkarılır (hiçbir şey yazılmaz), kullanıcı onaylayınca uygulanır.
Aynı dosya iki kez uygulanırsa aynı iş emirleri ikinci kez eklenmez.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.constants import VAT_RATE
from app.extensions import db
from app.models.models import Party, PartyType, WorkOrder, money
from app.services.search_service import tr_fold
from app.services.validation_service import neutralize_formula_prefix, normalize_display_name

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "doctor": ("doktor", "hekim", "dr", "doktor adi", "hekim adi", "dis hekimi", "musteri"),
    "date": ("tarih", "is tarihi", "gelis tarihi", "kayit tarihi", "teslim tarihi"),
    "patient": ("hasta", "hasta adi", "hasta adi soyadi", "hasta ad soyad"),
    "item": ("islem", "aparey", "is", "urun", "aparey turu", "islem adi", "yapilan is"),
    "price": ("tutar", "fiyat", "ucret", "aparey fiyati", "islem tutari", "toplam"),
    "extra": ("ekstra", "ekstra islem", "eklenti", "ekstralar"),
    "extra_price": ("ekstra tutar", "ekstra fiyat", "ekstra ucret", "ekstra tutari"),
    "notes": ("not", "notlar", "aciklama"),
    "remake": ("tamir", "garanti", "tamir garanti"),
    "opening": ("devreden", "devreden borc", "acilis borcu", "acilis bakiyesi", "bakiye", "onceki borc", "borc"),
}
TRUE_TEXTS = {"evet", "e", "x", "1", "var", "true", "tamir", "garanti"}


def _key(header: object) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", tr_fold(str(header or ""))).strip().replace("  ", " ")


_TITLES = re.compile(r"^(?:(?:dr|dt|doc|doç|prof|uzm|dis hekimi|diş hekimi)\b\.?\s*)+")


def doctor_key(name: object) -> str:
    """Eşleştirme anahtarı: büyük/küçük harf, Türkçe harf, "Dr."/"Dt." öneki, noktalama ve boşluk farkı yok sayılır."""
    text = tr_fold(str(name or "")).replace(".", " ")
    text = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", text)).strip()
    return _TITLES.sub("", text).strip()


def _column_map(header_row: tuple) -> dict[str, int]:
    found: dict[str, int] = {}
    for index, header in enumerate(header_row):
        key = _key(header)
        for field_name, aliases in HEADER_ALIASES.items():
            if key in aliases and field_name not in found:
                found[field_name] = index
                break
    return found


def parse_money(value: object) -> Decimal | None:
    """1250 · 1250,5 · 1.250,50 · 1,250.50 · ₺1.250 → Decimal."""
    if value is None or value == "" or str(value).strip() in ("-", "—"):
        return Decimal("0.00")
    if isinstance(value, (int, float, Decimal)):
        return money(Decimal(str(value)))
    raw = str(value).strip()
    # Harfle yazılmış ya da rakam içermeyen tutar ("dokuz yüz", "?", "sonra") sıfır sayılmaz, hata olur.
    if not re.search(r"\d", raw) or re.search(r"[^\W\d_]", re.sub(r"(?i)tl|try|₺", "", raw)):
        return None
    text = re.sub(r"[^\d,.\-]", "", raw)
    if "," in text and "." in text:
        decimal_sep = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        text = text.replace(thousands, "").replace(decimal_sep, ".")
    elif "," in text:
        whole, _, frac = text.rpartition(",")
        text = text.replace(",", "") if len(frac) == 3 and whole else text.replace(",", ".")
    elif text.count(".") > 1 or (text.count(".") == 1 and len(text.rpartition(".")[2]) == 3):
        text = text.replace(".", "")
    try:
        return money(Decimal(text))
    except InvalidOperation:
        return None


def parse_day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and 20000 < value < 80000:
        # Hücre sayı biçimindeyse Excel gün numarası gelir (1899-12-30 başlangıçlı).
        from datetime import timedelta

        return date(1899, 12, 30) + timedelta(days=int(value))
    text = str(value or "").strip().split(" ")[0]
    for pattern in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


@dataclass
class WorkRow:
    sheet: str
    row_no: int
    doctor_name: str
    party: Party | None
    work_date: date | None
    patient: str
    item: str
    price: Decimal | None
    extra: str
    extra_price: Decimal | None
    notes: str | None
    is_remake: bool
    errors: list[str] = field(default_factory=list)
    duplicate: bool = False

    @property
    def total(self) -> Decimal:
        return money((self.price or 0) + (self.extra_price or 0))

    @property
    def ok(self) -> bool:
        return not self.errors and not self.duplicate


@dataclass
class OpeningRow:
    sheet: str
    row_no: int
    doctor_name: str
    party: Party | None
    amount: Decimal | None
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class ImportPlan:
    work_rows: list[WorkRow] = field(default_factory=list)
    opening_rows: list[OpeningRow] = field(default_factory=list)
    new_doctors: list[str] = field(default_factory=list)
    skipped_sheets: list[str] = field(default_factory=list)
    overlap_doctors: list[str] = field(default_factory=list)

    @property
    def ready_work(self) -> list[WorkRow]:
        return [row for row in self.work_rows if row.ok]

    @property
    def ready_opening(self) -> list[OpeningRow]:
        return [row for row in self.opening_rows if row.ok]

    @property
    def error_count(self) -> int:
        return sum(1 for row in self.work_rows if row.errors) + sum(1 for row in self.opening_rows if row.errors)

    @property
    def duplicate_count(self) -> int:
        return sum(1 for row in self.work_rows if row.duplicate)

    @property
    def work_total(self) -> Decimal:
        return money(sum((row.total for row in self.ready_work), Decimal("0.00")))

    @property
    def opening_total(self) -> Decimal:
        return money(sum((row.amount or Decimal("0.00") for row in self.ready_opening), Decimal("0.00")))


def _cell(row: tuple, columns: dict[str, int], name: str) -> object:
    index = columns.get(name)
    return row[index] if index is not None and index < len(row) else None


def _text(value: object, limit: int) -> str:
    text = str(value).strip() if value is not None else ""
    return str(neutralize_formula_prefix(text))[:limit]


def build_plan(content: bytes, create_missing_doctors: bool = False) -> ImportPlan:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    dentists: dict[str, Party] = {}
    ambiguous: set[str] = set()
    for party in db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST)).scalars():
        name_key = doctor_key(party.name)
        if name_key in dentists and dentists[name_key].id != party.id:
            ambiguous.add(name_key)
        dentists[name_key] = party
    existing_keys = {
        (wo.party_id, wo.work_date, tr_fold(wo.patient_name or ""), money(wo.total_price))
        for wo in db.session.execute(db.select(WorkOrder)).scalars()
    }
    plan = ImportPlan()
    new_doctors: dict[str, str] = {}
    seen_keys: set = set()
    opening_seen: dict[str, int] = {}

    def resolve(name: str) -> tuple[Party | None, str | None]:
        if not name:
            return None, "Doktor adı boş."
        key = doctor_key(name)
        if key in ambiguous:
            return None, f"“{name}” birden fazla doktora uyuyor; Excel'de adı ayırt edici yazın."
        party = dentists.get(key)
        if party is not None:
            return party, None
        if create_missing_doctors:
            new_doctors.setdefault(key, name)
            return None, None
        return None, f"“{name}” adlı doktor sistemde yok."

    try:
        for sheet in workbook.worksheets:
            rows = list(sheet.iter_rows(values_only=True))
            header_index, columns = None, {}
            for index, row in enumerate(rows[:6]):
                candidate = _column_map(row)
                if "doctor" in candidate and len(candidate) >= 2:
                    header_index, columns = index, candidate
                    break
            if header_index is None:
                plan.skipped_sheets.append(sheet.title)
                continue
            is_work_sheet = "date" in columns and ("patient" in columns or "item" in columns)
            is_opening_sheet = "opening" in columns and not is_work_sheet
            if not (is_work_sheet or is_opening_sheet):
                plan.skipped_sheets.append(sheet.title)
                continue

            for offset, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
                if not row or all(value in (None, "") for value in row):
                    continue
                doctor_name = normalize_display_name(_text(_cell(row, columns, "doctor"), 200))
                party, doctor_error = resolve(doctor_name)
                if is_opening_sheet:
                    amount = parse_money(_cell(row, columns, "opening"))
                    opening = OpeningRow(sheet.title, offset, doctor_name, party, amount)
                    if doctor_error:
                        opening.errors.append(doctor_error)
                    if amount is None or amount < 0:
                        opening.errors.append("Borç tutarı okunamadı.")
                    if party is not None and party.previous_balance_payments:
                        opening.errors.append("Bu doktorun devreden borcuna ödeme girilmiş; değiştirilemez.")
                    if doctor_name and doctor_key(doctor_name) in opening_seen:
                        opening.errors.append(
                            f"Bu doktor devreden borçlarda {opening_seen[doctor_key(doctor_name)]}. satırda da var; tek satır olmalı."
                        )
                    elif doctor_name:
                        opening_seen[doctor_key(doctor_name)] = offset
                    plan.opening_rows.append(opening)
                    continue

                remake_value = tr_fold(str(_cell(row, columns, "remake") or ""))
                work = WorkRow(
                    sheet=sheet.title,
                    row_no=offset,
                    doctor_name=doctor_name,
                    party=party,
                    work_date=parse_day(_cell(row, columns, "date")),
                    patient=normalize_display_name(_text(_cell(row, columns, "patient"), 200)),
                    item=_text(_cell(row, columns, "item"), 500),
                    price=parse_money(_cell(row, columns, "price")),
                    extra=_text(_cell(row, columns, "extra"), 500),
                    extra_price=parse_money(_cell(row, columns, "extra_price")),
                    notes=_text(_cell(row, columns, "notes"), 2000) or None,
                    is_remake=remake_value in TRUE_TEXTS,
                )
                if doctor_error:
                    work.errors.append(doctor_error)
                if work.work_date is None:
                    work.errors.append("Tarih okunamadı.")
                if not work.patient and not work.item:
                    work.errors.append("Hasta veya işlem yok.")
                if work.price is None or work.extra_price is None:
                    work.errors.append("Tutar okunamadı.")
                elif work.price < 0 or work.extra_price < 0:
                    work.errors.append("Tutar negatif olamaz.")
                if not work.errors and party is not None:
                    key = (party.id, work.work_date, tr_fold(work.patient), work.total)
                    work.duplicate = key in existing_keys or key in seen_keys
                    seen_keys.add(key)
                plan.work_rows.append(work)
    finally:
        workbook.close()

    plan.new_doctors = sorted(new_doctors.values(), key=tr_fold)
    # Çifte sayım uyarısı: devreden borcu olan doktorun aktarılan iş emirleri de varsa, devreden borç bu
    # işlerin tarihinden ÖNCEKİ borç olmalı; aksi halde aynı iş iki kez borç yazılır.
    opening_keys = {doctor_key(row.doctor_name) for row in plan.ready_opening}
    plan.overlap_doctors = sorted(
        {row.doctor_name for row in plan.ready_work if doctor_key(row.doctor_name) in opening_keys}, key=tr_fold
    )
    return plan


def apply_plan(plan: ImportPlan) -> dict[str, int]:
    """Planı yazar: eksik doktorlar, iş emirleri (ay başına tek özet hesabı) ve açılış borçları."""
    from app.services.makbuz_service import generate_makbuz

    created_doctors: dict[str, Party] = {}
    for name in plan.new_doctors:
        party = Party(party_type=PartyType.DENTIST, name=name, is_active=True)
        db.session.add(party)
        created_doctors[doctor_key(name)] = party
    db.session.flush()

    def party_for(row_party: Party | None, name: str) -> Party | None:
        return row_party or created_doctors.get(doctor_key(name))

    periods: set[tuple[int, int, int]] = set()
    added = 0
    for row in plan.ready_work:
        target = party_for(row.party, row.doctor_name)
        if target is None or row.work_date is None:
            continue
        db.session.add(
            WorkOrder(
                party_id=target.id,
                work_date=row.work_date,
                patient_name=row.patient or "İsimsiz Hasta",
                apparatus_type=row.item or "İşlem",
                extra_addons=row.extra or None,
                apparatus_price=money(row.price or 0),
                extra_price=money(row.extra_price or 0),
                total_price=row.total,
                notes=row.notes,
                is_remake=row.is_remake,
            )
        )
        periods.add((target.id, row.work_date.year, row.work_date.month))
        added += 1
    db.session.flush()

    for party_id, year, month in sorted(periods):
        period_party = db.session.get(Party, party_id)
        kdv = bool(period_party and period_party.applies_kdv)
        generate_makbuz(party_id, year, month, vat_applied=kdv, vat_rate=VAT_RATE if kdv else Decimal("0.00"))

    openings = 0
    for opening in plan.ready_opening:
        opening_party = party_for(opening.party, opening.doctor_name)
        if opening_party is None:
            continue
        opening_party.previous_balance = money(opening.amount or 0)
        openings += 1

    db.session.commit()
    return {"doctors": len(created_doctors), "work_orders": added, "openings": openings, "periods": len(periods)}


def template_workbook() -> bytes:
    """Örnek şablon (hayali verilerle)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "İş emirleri"
    sheet.append(["Tarih", "Doktor", "Hasta", "İşlem", "Tutar", "Ekstra", "Ekstra tutar", "Not", "Tamir"])
    sheet.append(["05.12.2026", "Dr. Örnek Hekim", "Deniz Kurgu", "Hawley plağı", "1.250,00", "Vida", "150", "", ""])
    sheet.append(["12.12.2026", "Dr. Örnek Hekim", "Ece Hayal", "Bite plate", "1500", "", "", "Acil", "Evet"])
    openings = workbook.create_sheet("Devreden borçlar")
    openings.append(["Doktor", "Devreden borç"])
    openings.append(["Dr. Örnek Hekim", "4.000,00"])
    for ws in (sheet, openings):
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 18
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
