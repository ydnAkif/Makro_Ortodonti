from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum as PyEnum

from flask_login import UserMixin
from app.constants import VAT_RATE
from sqlalchemy import (
    Boolean,
    DateTime,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Enum as SQLEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin


class TreatmentCategory:
    ANA_ISLEMLER = "ana_islemler"
    EKSTRA_ISLEMLER = "ekstra_islemler"
    OTHER = "other"  # Bilinmeyen/sınıflandırılamayan kategoriler için genel geri dönüş değeri.

    ALL = [
        ANA_ISLEMLER,
        EKSTRA_ISLEMLER,
    ]


class PartyType(PyEnum):
    DENTIST = "dentist"
    PATIENT = "patient"
    DENTIST_CUSTOMER = "dentist_customer"
    COMPANY_CUSTOMER = "company_customer"


CATEGORY_LABELS = {
    TreatmentCategory.ANA_ISLEMLER: "Ana İşlemler",
    TreatmentCategory.EKSTRA_ISLEMLER: "Ekstra İşlemler",
    TreatmentCategory.OTHER: "Diğer",
    "mixed": "Karma",
}


class Party(Base, TimestampMixin):
    """Dentist / customer entity.

    Eski `Patient`/`Invoice` modelleri ve atıl STI sütunları
    (`first_name`, `last_name`, `date_of_birth`, `treatment_status`,
    `contact_person`, `contact_phone`, `referred_by_id`)
    migration 20261016_02 ve 20261017_01 ile kaldırılmıştır.
    """

    __tablename__ = "parties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    party_type: Mapped[PartyType] = mapped_column(
        SQLEnum(PartyType, values_callable=lambda obj: [e.value for e in obj]),
        nullable=False,
        default=PartyType.DENTIST,
        index=True,
    )
    # Common fields
    name: Mapped[str] = mapped_column(String(200), nullable=False)  # full name or company name
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    tax_id: Mapped[str | None] = mapped_column(String(50), nullable=True)  # TC Kimlik / Vergi No
    tax_office: Mapped[str | None] = mapped_column(String(100), nullable=True)  # Vergi Dairesi
    billing_title: Mapped[str | None] = mapped_column(String(200), nullable=True)  # Resmi Fatura Ünvanı
    notification_channel: Mapped[str] = mapped_column(
        String(20), default="whatsapp", nullable=False
    )  # whatsapp | email | both
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    quick_note: Mapped[str | None] = mapped_column(String(280), nullable=True)
    reminder_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    previous_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    applies_kdv: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    # Relationships
    work_orders: Mapped[list["WorkOrder"]] = relationship(back_populates="party", lazy="select")
    previous_balance_payments: Mapped[list["PartyPayment"]] = relationship(
        back_populates="party",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PartyPayment.payment_date.desc(), PartyPayment.id.desc()",
    )

    __table_args__ = (UniqueConstraint("name", "phone", "party_type", name="uq_party_identity"),)

    @property
    def display_name(self) -> str:
        return self.name

    @property
    def previous_balance_collected(self) -> Decimal:
        return money(
            sum(
                (payment.amount for payment in self.previous_balance_payments),
                Decimal("0.00"),
            )
        )

    @property
    def missing_fields(self) -> list[str]:
        """WhatsApp gönderimi ve (KDV'li doktorlarda) e-Fatura için eksik bilgiler."""
        missing = [] if self.phone else ["telefon"]
        if self.applies_kdv:
            missing += [
                label
                for label, value in (
                    ("e-posta", self.email),
                    ("TCKN/VKN", self.tax_id),
                    ("vergi dairesi", self.tax_office),
                    ("fatura ünvanı", self.billing_title),
                )
                if not (value or "").strip()
            ]
        return missing

    @property
    def previous_balance_outstanding(self) -> Decimal:
        return money(
            max(
                money(self.previous_balance or Decimal("0.00")) - self.previous_balance_collected,
                Decimal("0.00"),
            )
        )

    def __repr__(self) -> str:
        return f"<Party {self.display_name} ({self.party_type.value})>"


MONEY_SCALE = Decimal("0.01")
RATE_SCALE = Decimal("0.0001")


def money(value: object) -> Decimal:
    """Convert a monetary input without passing through binary floating point."""
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)


class Treatment(Base, TimestampMixin):
    """Catalog treatment/appliance price list item."""

    __tablename__ = "treatments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default=TreatmentCategory.ANA_ISLEMLER)
    price_eur: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # NOT: Sütun adı price_eur olsa da bu aslında katalog baz fiyatıdır.
    # currency alanına göre TL, EUR veya USD cinsinden olabilir.
    # Bu isim historical migration uyumluluğu için korunmaktadır.
    # Yeni kodlarda base_price property'ini kullanın.
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="TL")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    @property
    def base_price(self) -> Decimal:
        """Catalog base price (stored in price_eur column)."""
        return self.price_eur

    @base_price.setter
    def base_price(self, value: Decimal) -> None:
        self.price_eur = value

    @property
    def price(self) -> Decimal:
        """Alias for base_price so templates can uniformly access t.price."""
        return self.price_eur

    @property
    def price_formatted(self) -> str:
        """Return formatted price with correct currency symbol."""
        if self.currency == "USD":
            symbol = "$"
        elif self.currency == "EUR":
            symbol = "€"
        else:
            symbol = "₺"
        from app.services.formatting import format_number

        return f"{symbol}{format_number(self.price_eur)}"

    __table_args__ = (UniqueConstraint("name", name="uq_treatment_name"),)

    def __repr__(self) -> str:
        return f"<Treatment {self.name} {self.price_formatted}>"


class ExchangeRate(Base, TimestampMixin):
    __tablename__ = "exchange_rates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rate_date: Mapped[date] = mapped_column(nullable=False, index=True)
    eur_to_try: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    usd_to_try: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=True)
    source: Mapped[str] = mapped_column(String(50), default="ecb", nullable=False)

    __table_args__ = (UniqueConstraint("rate_date", "source", name="uq_exchange_rate_date_source"),)

    def __repr__(self) -> str:
        return f"<ExchangeRate {self.rate_date}: 1€ = {self.eur_to_try:.2f}₺, 1$ = {self.usd_to_try or 0:.2f}₺>"


class Settings(Base, TimestampMixin):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    DEFAULTS = {
        "clinic_name": "Makro Ortodonti",
        "clinic_address": "",
        "clinic_phone": "",
        "clinic_email": "",
        "clinic_logo_path": "",
        "tax_id": "",
        "invoice_prefix": "MKR",
        "invoice_next_number": "1",
        "invoice_footer_text": "",
        "default_exchange_rate_source": "ecb",
        "currency_symbol_eur": "€",
        "currency_symbol_try": "₺",
        "whatsapp_session_id": "",
        "whatsapp_phone_number": "",
    }

    def __repr__(self) -> str:
        return f"<Settings {self.key}={self.value}>"


class User(UserMixin, Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="staff", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), nullable=True, index=True)

    party: Mapped["Party | None"] = relationship(lazy="selectin")

    ROLE_ADMIN = "admin"
    ROLE_STAFF = "staff"
    ROLE_DENTIST = "dentist"

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


class WhatsAppSession(Base, TimestampMixin):
    __tablename__ = "whatsapp_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="disconnected", nullable=False)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    qr_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    STATUS_DISCONNECTED = "disconnected"
    STATUS_CONNECTING = "connecting"
    STATUS_CONNECTED = "connected"

    def __repr__(self) -> str:
        return f"<WhatsAppSession {self.session_id} ({self.status})>"


class PaymentMethod(PyEnum):
    CASH = "cash"
    CARD = "card"
    TRANSFER = "transfer"
    CHECK = "check"
    OTHER = "other"


class WorkOrder(Base, TimestampMixin):
    __tablename__ = "work_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"), nullable=False, index=True)
    work_date: Mapped[date] = mapped_column(nullable=False, index=True)
    apparatus_type: Mapped[str] = mapped_column(Text, nullable=False)
    extra_addons: Mapped[str | None] = mapped_column(Text, nullable=True)
    patient_name: Mapped[str] = mapped_column(String(200), nullable=False)
    apparatus_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    extra_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    exchange_rate_applied: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    eur_rate_applied: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    usd_rate_applied: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    line_items_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_remake: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    party: Mapped["Party"] = relationship(lazy="selectin")

    @staticmethod
    def _item_names(raw: str | None) -> list[str]:
        """Katalog seçimi JSON'u ({"name": ...}) veya düz metinden yalnızca adlar."""
        if not raw:
            return []
        import json

        try:
            val = json.loads(raw)
        except (ValueError, TypeError):
            val = None
        if isinstance(val, list):
            names = []
            for item in val:
                name = item.get("name", "") if isinstance(item, dict) else item
                if str(name).strip():
                    names.append(str(name).strip())
            return names
        from app.services.validation_service import normalize_optional_text

        # Eski kayıtlardaki "None", "-" gibi yer tutucular işlem adı değildir.
        return [part.strip() for part in raw.replace("\n", ",").split(",") if normalize_optional_text(part)]

    @property
    def apparatus_names(self) -> list[str]:
        return self._item_names(self.apparatus_type)

    @property
    def extra_names(self) -> list[str]:
        return self._item_names(self.extra_addons)

    def __repr__(self) -> str:
        return f"<WorkOrder {self.patient_name} ({self.apparatus_type}) ₺{self.total_price:.2f}>"


class Makbuz(Base, TimestampMixin):
    """Doktor bazlı, aylık, kalıcı makbuz kaydı (WorkOrder toplamlarının anlık görüntüsü)."""

    __tablename__ = "makbuzlar"

    STATUS_DRAFT = "draft"
    STATUS_SENT = "sent"
    STATUS_PAID = "paid"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    work_order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    vat_applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    vat_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    grand_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_DRAFT, index=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now().astimezone()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    paid_at: Mapped[date | None] = mapped_column(nullable=True)
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    payment_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)

    einvoice_invoice_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    einvoice_ettn: Mapped[str | None] = mapped_column(String(64), nullable=True)
    einvoice_status: Mapped[str | None] = mapped_column(String(30), nullable=True)  # pending | sent | error
    einvoice_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    einvoice_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    party: Mapped["Party"] = relationship(lazy="selectin")
    payment_entries: Mapped[list["MakbuzPayment"]] = relationship(
        back_populates="makbuz",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="MakbuzPayment.payment_date.desc(), MakbuzPayment.id.desc()",
    )

    __table_args__ = (UniqueConstraint("party_id", "year", "month", name="uq_makbuz_party_period"),)

    def recalculate_totals(self) -> None:
        self.vat_rate = (
            (self.vat_rate if self.vat_rate is not None else VAT_RATE) if self.vat_applied else Decimal("0.00")
        )
        self.vat_amount = money(self.subtotal * self.vat_rate / Decimal("100")) if self.vat_applied else Decimal("0.00")
        self.grand_total = money(self.subtotal + self.vat_amount)

    @property
    def collected_amount(self) -> Decimal:
        if self.payment_entries:
            raw_total = money(sum((entry.amount for entry in self.payment_entries), Decimal("0.00")))
            return min(self.grand_total, raw_total) if self.grand_total > 0 else raw_total
        return (
            min(self.grand_total, money(self.paid_amount or Decimal("0.00")))
            if self.grand_total > 0
            else money(self.paid_amount or Decimal("0.00"))
        )

    @property
    def outstanding_amount(self) -> Decimal:
        return money(max(self.grand_total - self.collected_amount, Decimal("0.00")))

    @property
    def is_partially_paid(self) -> bool:
        return Decimal("0.00") < self.collected_amount < self.grand_total

    @property
    def affects_balance(self) -> bool:
        """Whether this summary must participate in financial totals.

        In V3, all work orders and generated summaries participate in financial totals immediately.
        """
        return True

    def __repr__(self) -> str:
        return f"<Makbuz {self.party_id} {self.year}-{self.month:02d} ₺{self.grand_total:.2f} ({self.status})>"


class Receipt(Base, TimestampMixin):
    """Tahsilat fişi: kasaya giren tek bir ödeme.

    Bir ödeme güncel döneme, eski açık dönemlere ve açılış borcuna
    bölünebilir; bölünen her parça (MakbuzPayment / PartyPayment) aynı fişe
    bağlanır. Geri alma işlemi bütün parçaların finansal etkisini kaldırır; fiş
    numarası, iptal bilgisi ve dağıtım görüntüsü geçmişte saklanır.
    """

    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receipt_no: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"), nullable=False, index=True)
    payment_date: Mapped[date] = mapped_column(nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(30), nullable=False, default=PaymentMethod.CASH.value)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    voided_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    allocations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)

    party: Mapped["Party"] = relationship(lazy="selectin")
    makbuz_entries: Mapped[list["MakbuzPayment"]] = relationship(back_populates="receipt", lazy="selectin")
    party_entries: Mapped[list["PartyPayment"]] = relationship(back_populates="receipt", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Receipt {self.receipt_no} ₺{self.amount:.2f}>"


class ReceiptSequence(Base):
    __tablename__ = "receipt_sequences"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False)


class DispatchRun(Base, TimestampMixin):
    """Durable monthly delivery lease; successful recipients remain marked sent."""

    __tablename__ = "dispatch_runs"

    period: Mapped[str] = mapped_column(String(7), primary_key=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class MakbuzPayment(Base, TimestampMixin):
    """A single collection movement allocated to a monthly doctor receipt."""

    __tablename__ = "makbuz_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    makbuz_id: Mapped[int] = mapped_column(ForeignKey("makbuzlar.id"), nullable=False, index=True)
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipts.id"), nullable=True, index=True)
    payment_date: Mapped[date] = mapped_column(nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(30), nullable=False, default=PaymentMethod.CASH.value)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    makbuz: Mapped["Makbuz"] = relationship(back_populates="payment_entries", lazy="selectin")
    receipt: Mapped["Receipt | None"] = relationship(back_populates="makbuz_entries", lazy="selectin")

    def __repr__(self) -> str:
        return f"<MakbuzPayment {self.makbuz_id} ₺{self.amount:.2f} {self.payment_date}>"


class PartyPayment(Base, TimestampMixin):
    """A collection movement applied directly to a doctor's opening debt."""

    __tablename__ = "party_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"), nullable=False, index=True)
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipts.id"), nullable=True, index=True)
    payment_date: Mapped[date] = mapped_column(nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(30), nullable=False, default=PaymentMethod.CASH.value)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    party: Mapped["Party"] = relationship(back_populates="previous_balance_payments", lazy="selectin")
    receipt: Mapped["Receipt | None"] = relationship(back_populates="party_entries", lazy="selectin")

    def __repr__(self) -> str:
        return f"<PartyPayment {self.party_id} ₺{self.amount:.2f} {self.payment_date}>"


class MakbuzSendLog(Base, TimestampMixin):
    """WhatsApp makbuz gönderimlerinin kalıcı geçmişi (batch bazlı, doktor başına bir satır)."""

    __tablename__ = "makbuz_send_logs"

    TRIGGER_MANUAL = "manual"
    TRIGGER_SCHEDULER = "scheduler"
    TRIGGER_REMINDER = "reminder"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    makbuz_id: Mapped[int | None] = mapped_column(ForeignKey("makbuzlar.id"), nullable=True, index=True)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), nullable=True, index=True)

    # Snapshot fields so history stays readable if the doctor/makbuz changes
    doctor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)

    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(20), nullable=False, default=TRIGGER_MANUAL)

    def __repr__(self) -> str:
        return f"<MakbuzSendLog {self.doctor_name} {self.year}-{self.month:02d} {'ok' if self.success else 'fail'}>"


class LoginAttempt(Base, TimestampMixin):
    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ip_address: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    is_successful: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def __repr__(self) -> str:
        return f"<LoginAttempt {self.username} from {self.ip_address} - {'SUCCESS' if self.is_successful else 'FAIL'} at {self.created_at}>"


class AuditLog(Base):
    """Append-only trace of data mutations; application code never updates rows."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now().astimezone(), index=True
    )
    actor_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    actor_username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(50), nullable=True)
    endpoint: Mapped[str | None] = mapped_column(String(150), nullable=True)
    changes_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    actor: Mapped["User | None"] = relationship(lazy="joined")


class Notification(Base, TimestampMixin):
    """Kalıcı operasyon uyarısı; okuma durumu kullanıcıya aittir."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_key: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    target_url: Mapped[str] = mapped_column(String(250), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class NotificationRead(Base):
    __tablename__ = "notification_reads"
    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class EInvoiceSequence(Base):
    __tablename__ = "einvoice_sequences"
    prefix: Mapped[str] = mapped_column(String(3), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False)


class EInvoiceDocument(Base, TimestampMixin):
    """Entegratöre gönderilmemiş UBL-TR hazırlık modeli; resmi fatura değildir."""

    __tablename__ = "einvoice_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Aylık işe göre taslak makbuz_id, tahsilata göre (ödenen tutar kadar) taslak receipt_id taşır.
    makbuz_id: Mapped[int | None] = mapped_column(ForeignKey("makbuzlar.id"), nullable=True, unique=True)
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipts.id"), nullable=True, unique=True)
    invoice_no: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    ettn: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="prepared")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    source_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)


class FeatureUsage(Base):
    """Günlük ekran/eylem kullanım sayısı; kişisel veri tutmaz."""

    __tablename__ = "feature_usage"
    endpoint: Mapped[str] = mapped_column(String(120), primary_key=True)
    method: Mapped[str] = mapped_column(String(8), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
