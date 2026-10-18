"""UBL-TR hazırlık çekirdeği. Entegratör, gönderim veya resmi belge üretmez.

Model UBL 2.1 alanlarını temsil eder; GİB XSD/Schematron doğrulaması ve imza
seçilen entegratörün test ortamında ayrıca yapılacaktır. VKN uzunluğundan
mükellefiyet veya e-Fatura/e-Arşiv kararı türetilmez.
"""

from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
import json
import hashlib
import re
from typing import Protocol, runtime_checkable
from uuid import uuid4

from sqlalchemy import case
from sqlalchemy.dialects.sqlite import insert

from app.constants import MONTH_NAMES
from app.extensions import db
from app.models.models import EInvoiceDocument, EInvoiceSequence, Makbuz, Party, money
from app.services.settings_service import get_setting


@dataclass(frozen=True)
class InvoiceParty:
    title: str
    tax_id: str
    tax_office: str
    email: str
    address: str


@dataclass(frozen=True)
class InvoiceLine:
    description: str
    net: Decimal
    vat_rate: Decimal
    vat: Decimal


@dataclass(frozen=True)
class UBLTRDocument:
    invoice_no: str
    ettn: str
    issue_date: date
    seller: InvoiceParty
    buyer: InvoiceParty
    lines: tuple[InvoiceLine, ...]
    subtotal: Decimal
    vat_amount: Decimal
    payable: Decimal
    currency: str = "TRY"
    ubl_version: str = "2.1"
    customization_id: str = "TR1.2"
    invoice_type: str = "UNRESOLVED"
    note: str = "Hazırlık belgesidir; resmi fatura değildir."

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, default=str, sort_keys=True)


@dataclass(frozen=True)
class TaxpayerResult:
    registered: bool
    alias: str | None = None


@dataclass(frozen=True)
class ProviderResult:
    status: str
    reference: str


@runtime_checkable
class EInvoiceProvider(Protocol):
    def lookup_taxpayer(self, tax_id: str) -> TaxpayerResult: ...
    def submit(self, document: UBLTRDocument) -> ProviderResult: ...
    def status(self, reference: str) -> ProviderResult: ...


def resolve_invoice_type(provider: EInvoiceProvider, tax_id: str) -> str:
    """Yalnız mükellef sorgusunun sonucu; kimlik uzunluğu bir karar değildir."""
    return "EFATURA" if provider.lookup_taxpayer(tax_id).registered else "EARSIV"


def missing_invoice_fields(party: Party) -> list[str]:
    fields = [
        ("e-posta", party.email),
        ("TCKN/VKN", party.tax_id),
        ("vergi dairesi", party.tax_office),
        ("fatura ünvanı", party.billing_title),
        ("adres", party.address),
    ]
    missing = [label for label, value in fields if not (value or "").strip()]
    if party.tax_id and not re.fullmatch(r"\d{10,11}", party.tax_id.strip()):
        missing.append("geçerli TCKN/VKN")
    if party.email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", party.email.strip()):
        missing.append("geçerli e-posta")
    return missing


def next_invoice_number(year: int, prefix: str = "MKR") -> str:
    if not re.fullmatch(r"[A-Z]{3}", prefix) or not 2000 <= year <= 9999:
        raise ValueError("Belge ön eki üç büyük harf, yıl 2000–9999 olmalıdır.")
    # SQLite upsert tek yazma kilidi altında sayıyı ayırır; aynı süreçteki
    # Waitress iş parçacıkları da aynı numarayı alamaz. Commit çağırana aittir.
    # Nötr adlara taşınmış eski belge numaralarını da tüketilmiş say.
    # Sayacın boş veya eski kalması geçmiş numaraları yeniden kullandırmaz.
    stem = f"{prefix}{year}"
    legacy = db.session.scalars(
        db.select(Makbuz.einvoice_invoice_no).where(Makbuz.einvoice_invoice_no.like(stem + "%"))
    )
    reserved = max(
        (
            int(number[7:])
            for number in legacy
            if number and len(number) == 16 and number[7:].isascii() and number[7:].isdigit()
        ),
        default=0,
    )
    initial = insert(EInvoiceSequence).values(prefix=prefix, year=year, last_number=reserved + 1)
    statement = initial.on_conflict_do_update(
        index_elements=["prefix", "year"],
        set_={
            "last_number": case(
                (EInvoiceSequence.last_number < reserved, reserved + 1), else_=EInvoiceSequence.last_number + 1
            )
        },
    ).returning(EInvoiceSequence.last_number)
    number = db.session.scalar(statement)
    if number is None or number > 999999999:
        raise ValueError("Belge numara aralığı doldu.")
    return f"{prefix}{year}{number:09d}"


def prepare_document(summary: Makbuz) -> EInvoiceDocument:
    party = summary.party
    if not party.applies_kdv:
        raise ValueError("Yalnız KDV uygulanan doktorlar hazırlanabilir.")
    missing = missing_invoice_fields(party)
    if missing:
        raise ValueError("Eksik veya geçersiz doktor bilgileri: " + ", ".join(missing))
    if summary.einvoice_status not in (None, "prepared", "stale", "error"):
        raise ValueError("İşlenmiş belge yeniden hazırlanamaz.")
    if (
        not summary.vat_applied
        or summary.subtotal <= 0
        or money(summary.subtotal + summary.vat_amount) != money(summary.grand_total)
        or money(summary.subtotal * summary.vat_rate / Decimal("100")) != money(summary.vat_amount)
    ):
        raise ValueError("Dönemin KDV ve tutarlarını kontrol edin.")
    seller = InvoiceParty(
        get_setting("clinic_name"),
        get_setting("tax_id"),
        get_setting("clinic_tax_office"),
        get_setting("clinic_email"),
        get_setting("clinic_address"),
    )
    if not all((seller.title, seller.tax_id, seller.tax_office, seller.email, seller.address)):
        raise ValueError("Önce laboratuvarın ünvan, vergi no, vergi dairesi, e-posta ve adres bilgilerini tamamlayın.")
    existing = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id == summary.id))
    # Legacy alanlarda kayıtlı numara/ETTN korunur; yeni hazırlık kendi sırasını alır.
    if existing is None and (summary.einvoice_invoice_no or summary.einvoice_ettn):
        raise ValueError("Önceden belge bilgisi kayıtlı; sahibiyle kontrol edin.")
    invoice_no = existing.invoice_no if existing else next_invoice_number(date.today().year)
    ettn = existing.ettn if existing else str(uuid4())
    document = UBLTRDocument(
        invoice_no,
        ettn,
        date.fromisoformat(json.loads(existing.payload_json)["issue_date"]) if existing else date.today(),
        seller,
        InvoiceParty(
            party.billing_title or "",
            party.tax_id or "",
            party.tax_office or "",
            party.email or "",
            party.address or "",
        ),
        (
            InvoiceLine(
                f"{MONTH_NAMES[summary.month]} {summary.year} ortodontik laboratuvar hizmeti",
                money(summary.subtotal),
                summary.vat_rate,
                money(summary.vat_amount),
            ),
        ),
        money(summary.subtotal),
        money(summary.vat_amount),
        money(summary.grand_total),
    )
    row = existing or EInvoiceDocument(makbuz_id=summary.id, invoice_no=invoice_no, ettn=ettn)
    row.payload_json = document.to_json()
    row.status = "prepared"
    row.source_digest = preparation_digest(summary)
    db.session.add(row)
    summary.einvoice_invoice_no = invoice_no
    summary.einvoice_ettn = ettn
    summary.einvoice_status = "prepared"
    summary.einvoice_error = None
    db.session.flush()
    return row


def preparation_digest(summary: Makbuz) -> str:
    party = summary.party
    source = [
        summary.party_id,
        summary.year,
        summary.month,
        str(summary.subtotal),
        str(summary.vat_rate),
        str(summary.vat_amount),
        str(summary.grand_total),
        summary.vat_applied,
        party.applies_kdv,
        party.billing_title,
        party.tax_id,
        party.tax_office,
        party.email,
        party.address,
    ]
    source += [
        get_setting(key) for key in ("clinic_name", "tax_id", "clinic_tax_office", "clinic_email", "clinic_address")
    ]
    return hashlib.sha256(json.dumps(source, ensure_ascii=False).encode()).hexdigest()


def preparation_is_current(row: EInvoiceDocument, summary: Makbuz) -> bool:
    return row.status == "prepared" and row.source_digest == preparation_digest(summary)


def invalidate_preparation(summary: Makbuz) -> None:
    row = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id == summary.id))
    if row and row.status == "prepared" and not preparation_is_current(row, summary):
        row.status = "stale"
        summary.einvoice_status = "stale"


AUTO_MODES = {
    "manual": "Elle · her doktor için düğmeyle",
    "monthly": "Ay sonunda toplu (önerilen) · ayın 1'inde önceki ay için",
    "payment": "Tahsilat alınınca · ödenen tutar kadar (KDV dahil)",
}


def auto_mode() -> str:
    mode = get_setting("einvoice_auto_mode", "manual")
    return mode if mode in AUTO_MODES else "manual"


def _needs_preparation(summary: Makbuz) -> bool:
    row = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id == summary.id))
    return row is None or (row.status in ("prepared", "stale") and not preparation_is_current(row, summary))


def prepare_many(summaries: list[Makbuz]) -> tuple[int, list[str]]:
    """Uygun dönemlerin taslaklarını hazırlar; hazırlanamayanları nedeniyle döndürür.

    Her dönem kendi kayıt noktasında (savepoint) hazırlanır: biri hata verirse
    diğerleri ve çağıranın işlemi etkilenmez. Güncel taslağı olanlar atlanır.
    """
    prepared, skipped = 0, []
    for summary in summaries:
        party = summary.party
        if not party or not party.applies_kdv or summary.subtotal <= 0 or not _needs_preparation(summary):
            continue
        try:
            with db.session.begin_nested():
                prepare_document(summary)
            prepared += 1
        except ValueError as exc:
            skipped.append(f"{party.display_name}: {exc}")
    return prepared, skipped


def period_summaries(year: int, month: int) -> list[Makbuz]:
    from app.models.models import PartyType

    return list(
        db.session.scalars(
            db.select(Makbuz)
            .join(Party)
            .where(
                Party.party_type == PartyType.DENTIST,
                Party.applies_kdv.is_(True),
                Makbuz.year == year,
                Makbuz.month == month,
                Makbuz.subtotal > 0,
            )
            .order_by(Party.name)
        )
    )


def prepare_after_payment(receipt) -> None:
    """Ayar "tahsilat alınınca" ise ödenen tutar kadar fatura taslağı hazırlar; ödemeyi asla engellemez."""
    if auto_mode() != "payment":
        return
    try:
        with db.session.begin_nested():
            prepare_receipt_document(receipt)
    except ValueError:
        pass


def delete_draft(summary: Makbuz) -> str:
    """Gönderilmemiş taslağı siler; son ayrılan numaraysa sayacı geri alır (boşluk kalmaz)."""
    row = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id == summary.id))
    if row is None:
        raise ValueError("Bu dönem için silinecek fatura taslağı yok.")
    if row.status not in ("prepared", "stale"):
        raise ValueError("Entegratöre gönderilmiş belge silinemez.")
    number = row.invoice_no
    prefix, year, serial = number[:3], number[3:7], number[7:]
    sequence = db.session.get(EInvoiceSequence, (prefix, int(year))) if year.isdigit() else None
    if sequence is not None and serial.isdigit() and sequence.last_number == int(serial):
        sequence.last_number -= 1
    db.session.delete(row)
    summary.einvoice_invoice_no = None
    summary.einvoice_ettn = None
    summary.einvoice_status = None
    summary.einvoice_error = None
    db.session.flush()
    return number


def _seller() -> InvoiceParty:
    seller = InvoiceParty(
        get_setting("clinic_name"),
        get_setting("tax_id"),
        get_setting("clinic_tax_office"),
        get_setting("clinic_email"),
        get_setting("clinic_address"),
    )
    if not all((seller.title, seller.tax_id, seller.tax_office, seller.email, seller.address)):
        raise ValueError("Önce laboratuvarın ünvan, vergi no, vergi dairesi, e-posta ve adres bilgilerini tamamlayın.")
    return seller


def receipt_split(amount: Decimal) -> tuple[Decimal, Decimal]:
    """Ödenen tutar KDV dahildir: matrah + KDV = ödenen (KDV %10)."""
    from app.constants import VAT_RATE

    gross = money(amount)
    net = money(gross * Decimal("100") / (Decimal("100") + VAT_RATE))
    return net, money(gross - net)


def receipt_digest(receipt) -> str:
    party = receipt.party
    source = [
        receipt.id,
        str(receipt.amount),
        str(receipt.payment_date),
        bool(receipt.voided_at),
        party.billing_title,
        party.tax_id,
        party.tax_office,
        party.email,
        party.address,
    ]
    source += [
        get_setting(key) for key in ("clinic_name", "tax_id", "clinic_tax_office", "clinic_email", "clinic_address")
    ]
    return hashlib.sha256(json.dumps(source, ensure_ascii=False).encode()).hexdigest()


def receipt_document(receipt) -> EInvoiceDocument | None:
    return db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.receipt_id == receipt.id))


def receipt_draft_is_current(row: EInvoiceDocument, receipt) -> bool:
    return row.status == "prepared" and row.source_digest == receipt_digest(receipt)


def prepare_receipt_document(receipt) -> EInvoiceDocument:
    """Tahsilat fişindeki ödenen tutar kadar (KDV dahil) fatura taslağı; hangi borca dağıtıldığına bakmaz."""
    from app.constants import VAT_RATE

    party = receipt.party
    if receipt.voided_at:
        raise ValueError("İptal edilmiş tahsilat için fatura hazırlanamaz.")
    if not party.applies_kdv:
        raise ValueError("Yalnız KDV uygulanan doktorlar için fatura hazırlanır.")
    missing = missing_invoice_fields(party)
    if missing:
        raise ValueError("Eksik veya geçersiz doktor bilgileri: " + ", ".join(missing))
    seller = _seller()
    existing = receipt_document(receipt)
    if existing and existing.status not in ("prepared", "stale"):
        raise ValueError("İşlenmiş belge yeniden hazırlanamaz.")
    net, vat = receipt_split(receipt.amount)
    invoice_no = existing.invoice_no if existing else next_invoice_number(date.today().year)
    ettn = existing.ettn if existing else str(uuid4())
    document = UBLTRDocument(
        invoice_no,
        ettn,
        date.fromisoformat(json.loads(existing.payload_json)["issue_date"]) if existing else date.today(),
        seller,
        InvoiceParty(
            party.billing_title or "",
            party.tax_id or "",
            party.tax_office or "",
            party.email or "",
            party.address or "",
        ),
        (
            InvoiceLine(
                f"Ortodontik laboratuvar hizmeti · {receipt.payment_date.strftime('%d.%m.%Y')} ödemesi ({receipt.receipt_no})",
                net,
                VAT_RATE,
                vat,
            ),
        ),
        net,
        vat,
        money(receipt.amount),
    )
    row = existing or EInvoiceDocument(receipt_id=receipt.id, invoice_no=invoice_no, ettn=ettn)
    row.payload_json = document.to_json()
    row.status = "prepared"
    row.source_digest = receipt_digest(receipt)
    db.session.add(row)
    db.session.flush()
    return row


def delete_receipt_draft(receipt) -> str:
    row = receipt_document(receipt)
    if row is None:
        raise ValueError("Bu tahsilat için silinecek fatura taslağı yok.")
    if row.status not in ("prepared", "stale"):
        raise ValueError("Entegratöre gönderilmiş belge silinemez.")
    number = row.invoice_no
    prefix, year, serial = number[:3], number[3:7], number[7:]
    sequence = db.session.get(EInvoiceSequence, (prefix, int(year))) if year.isdigit() else None
    if sequence is not None and serial.isdigit() and sequence.last_number == int(serial):
        sequence.last_number -= 1
    db.session.delete(row)
    db.session.flush()
    return number
