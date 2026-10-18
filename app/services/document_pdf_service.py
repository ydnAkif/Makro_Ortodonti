"""Tahsilat fişi ve doktor cari ekstresi PDF çıktıları."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from app.services.base_pdf import BasePDF
from app.services.settings_service import get_clinic_identity
from app.services.formatting import format_tl

DISCLAIMER = "Bilgilendirme amaçlıdır; resmi fatura veya makbuz değildir."


def _tl(value: Decimal) -> str:
    return format_tl(value)


class DocumentPDF(BasePDF):
    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        clinic = get_clinic_identity()
        self.clinic_name = clinic["clinic_name"]
        self.contacts = "  |  ".join(v for v in (clinic["clinic_phone"], clinic["clinic_email"]) if v)
        self.doc_title = title
        self.doc_subtitle = subtitle

    def header(self):
        self.draw_header_banner(self.clinic_name, self.contacts, self.doc_title, self.doc_subtitle)

    def footer(self):
        self.draw_footer_bar(DISCLAIMER)

    def facts(self, rows: Sequence[tuple[str, str]], columns: int = 2) -> None:
        """Etiket/değer kutusu."""
        top = self.get_y()
        line_h = 6.5
        per_col = (len(rows) + columns - 1) // columns
        height = per_col * line_h + 8
        self.set_fill_color(*self.SURFACE)
        self.set_draw_color(*self.LINE)
        self.rect(12, top, 186, height, style="DF")
        col_w = 186 / columns
        for index, (label, value) in enumerate(rows):
            col, row = divmod(index, per_col)
            x = 16 + col * col_w
            y = top + 4 + row * line_h
            self.set_xy(x, y)
            self.set_font(self.default_font, "", 7.5)
            self.set_text_color(*self.MUTED)
            self.cell(col_w * 0.42, line_h, self._safe_text(label))
            self.set_font(self.default_font, "B", 8)
            self.set_text_color(*self.INK)
            self.cell(col_w * 0.5, line_h, self._safe_text(value))
        self.set_y(top + height + 6)

    def data_table(
        self, headers: Sequence[str], widths: Sequence[float], rows: Sequence[Sequence[str]], aligns: str
    ) -> None:
        def head() -> None:
            self.set_fill_color(*self.INK)
            self.set_text_color(255, 255, 255)
            self.set_font(self.default_font, "B", 7.5)
            for width, label, align in zip(widths, headers, aligns):
                self.cell(width, 8, self._safe_text(label), fill=True, align=align)
            self.ln()

        head()
        self.set_font(self.default_font, "", 7.5)
        for index, row in enumerate(rows):
            if self.get_y() > 262:
                self.add_page()
                head()
                self.set_font(self.default_font, "", 7.5)
            self.set_fill_color(*(self.SURFACE if index % 2 else self.WHITE))
            self.set_text_color(*self.INK)
            for width, value, align in zip(widths, row, aligns):
                self.cell(width, 7, self._safe_text(value)[:70], fill=True, align=align)
            self.ln()
        self.ln(3)

    def total_line(self, label: str, value: str, strong: bool = False) -> None:
        self.set_x(110)
        self.set_font(self.default_font, "B" if strong else "", 9 if strong else 8)
        self.set_text_color(*(self.POSITIVE if strong and self.doc_title == "ÖDEME FİŞİ" else self.INK))
        self.cell(52, 7, self._safe_text(label))
        self.cell(36, 7, self._safe_text(value), align="R")
        self.ln()

    def summary_box(self, rows: Sequence[tuple[str, str, str]], note: str = "") -> None:
        """Renkli özet kutusu. rows: (etiket, değer, tür) — tür: plain | total | paid | due | clear."""
        if self.get_y() > 220:
            self.add_page()
        fills = {
            "plain": self.SURFACE,
            "total": (238, 236, 253),
            "paid": (226, 243, 236),
            "due": (250, 230, 227),
            "clear": (226, 243, 236),
        }
        colors = {
            "plain": self.INK,
            "total": self.AQUA_DARK,
            "paid": self.POSITIVE,
            "due": self.DANGER,
            "clear": self.POSITIVE,
        }
        left, width = 100, 98
        self.set_draw_color(*self.LINE)
        for label, value, kind in rows:
            strong = kind in ("total", "due", "clear", "paid")
            height = 9 if kind in ("due", "clear") else 7.5
            self.set_fill_color(*fills[kind])
            self.set_x(left)
            if kind in ("due", "clear", "paid"):
                # Vurgulu satır: solda renkli şerit.
                self.set_fill_color(*colors[kind])
                self.rect(left, self.get_y(), 1.6, height, style="F")
                self.set_fill_color(*fills[kind])
            self.set_font(self.default_font, "B" if strong else "", 10 if kind in ("due", "clear") else 8.5)
            self.set_text_color(*(colors[kind] if strong else self.MUTED))
            self.cell(width * 0.58, height, self._safe_text("  " + label), fill=True)
            self.set_text_color(*colors[kind])
            self.cell(width * 0.42, height, self._safe_text(value + "  "), fill=True, align="R")
            self.ln(height + 1.2)
        if note:
            self.set_x(left)
            self.set_font(self.default_font, "", 7.8)
            self.set_text_color(*self.MUTED)
            self.multi_cell(width, 4.6, self._safe_text(note))
        self.ln(2)

    def bytes(self) -> bytes:
        output = self.output()
        return bytes(output) if isinstance(output, (bytes, bytearray)) else str(output).encode("latin-1", "ignore")


def generate_receipt_pdf(receipt, allocations: list[dict], method_labels: dict[str, str]) -> bytes:
    pdf = DocumentPDF("İPTAL EDİLMİŞ ÖDEME FİŞİ" if receipt.voided_at else "ÖDEME FİŞİ", receipt.receipt_no)
    pdf.add_page()
    if receipt.voided_at:
        pdf.set_font(pdf.default_font, "B", 10)
        pdf.multi_cell(
            0, 7, pdf._safe_text(f"İPTAL · {receipt.voided_at:%d.%m.%Y %H:%M} · {receipt.void_reason or ''}")
        )
    pdf.facts(
        [
            ("Doktor", receipt.party.name if receipt.party else "-"),
            ("Fiş no", receipt.receipt_no),
            ("Tarih", receipt.payment_date.strftime("%d.%m.%Y")),
            ("Yöntem", method_labels.get(receipt.method, receipt.method)),
            ("Referans", receipt.reference or "-"),
            ("Tutar", _tl(receipt.amount)),
        ]
    )
    pdf.data_table(
        ("Ödemenin kapattığı hesap", "Tutar"),
        (140, 46),
        [(row["label"], _tl(row["amount"])) for row in allocations],
        "LR",
    )
    pdf.total_line("İptal edilen tutar" if receipt.voided_at else "Ödenen tutar", _tl(receipt.amount), strong=True)

    # Hesap özetindeki gibi: mahsup edilen her ayın işleri, KDV'si ve kalan borcu.
    for row in allocations:
        period = row.get("period")
        if not period:
            continue
        if pdf.get_y() > 230:
            pdf.add_page()
        pdf.ln(4)
        pdf.set_font(pdf.default_font, "B", 9.5)
        pdf.set_text_color(*pdf.INK)
        pdf.cell(186, 7, pdf._safe_text(f"{row['label']} · işlem dökümü"))
        pdf.ln(8)
        table_rows = []
        for order in period["orders"]:
            wo = order["wo"]
            for index, line in enumerate(order["lines"]):
                table_rows.append(
                    (
                        wo.work_date.strftime("%d.%m.%Y") if index == 0 else "",
                        (wo.patient_name or "") if index == 0 else "",
                        line.name,
                        _tl(line.amount),
                    )
                )
        if not table_rows:
            table_rows.append(("", "", "Bu dönemde iş emri bulunmuyor.", ""))
        pdf.data_table(("Tarih", "Hasta", "İşlem", "Tutar"), (24, 52, 76, 34), table_rows, "LLLR")
        summary = [("Bu ayki işler (KDV hariç)", _tl(period["subtotal"]), "plain")]
        if period["vat"]:
            summary.append((f"KDV (%{period['vat_rate']:.0f})", _tl(period["vat"]), "plain"))
        summary.append(("Bu ayın toplam tutarı", _tl(period["total"]), "total"))
        summary.append(("Bu ödemeyle düşülen", "-" + _tl(row["amount"]), "paid"))
        outstanding = period["outstanding"]
        month = row["label"].replace(" hesap özeti", "")
        if outstanding > 0:
            summary.append(("Bu ay için kalan borcunuz", _tl(outstanding), "due"))
            note = (
                f"Bu ödemeyle {month} hesabınızdan {_tl(row['amount'])} düşülmüştür; "
                f"bu ay için kalan borcunuz {_tl(outstanding)}'dir."
            )
        else:
            summary.append(("Bu ay için borcunuz kalmadı", _tl(Decimal("0.00")), "clear"))
            note = f"Bu ödemeyle {month} hesabınız tamamen kapanmıştır. Teşekkür ederiz."
        pdf.summary_box(summary, note)
    if receipt.notes:
        pdf.ln(4)
        pdf.set_font(pdf.default_font, "", 8)
        pdf.set_text_color(*pdf.MUTED)
        pdf.multi_cell(186, 5, pdf._safe_text(f"Not: {receipt.notes}"))
    return pdf.bytes()


def generate_ledger_pdf(ledger) -> bytes:
    """Doktor cari ekstresi (app.services.ledger_service.Ledger)."""
    period = f"{ledger.start.strftime('%d.%m.%Y')} – {ledger.end.strftime('%d.%m.%Y')}"
    pdf = DocumentPDF("CARİ EKSTRE", period)
    pdf.add_page()
    pdf.facts(
        [
            ("Doktor", ledger.party.name),
            ("Dönem", period),
            ("Açılış bakiyesi", _tl(ledger.opening_balance)),
            ("Borç (iş + KDV)", _tl(ledger.total_debit)),
            ("Ödenen", _tl(ledger.total_credit)),
            ("Kapanış bakiyesi", _tl(ledger.closing_balance)),
        ]
    )
    rows = [("", "Açılış bakiyesi", "", "", _tl(ledger.opening_balance))]
    rows += [
        (
            line.date.strftime("%d.%m.%Y"),
            line.description,
            _tl(line.debit) if line.debit else "",
            _tl(line.credit) if line.credit else "",
            _tl(line.balance),
        )
        for line in ledger.lines
    ]
    pdf.data_table(("Tarih", "Açıklama", "Borç", "Ödenen", "Bakiye"), (22, 92, 24, 24, 24), rows, "LLRRR")
    pdf.total_line("Kapanış bakiyesi", _tl(ledger.closing_balance), strong=True)
    return pdf.bytes()
