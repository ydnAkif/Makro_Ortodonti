from fpdf.enums import MethodReturnValue, XPos, YPos

from app.services.base_pdf import BasePDF

from app.constants import MONTH_NAMES
from app.services.formatting import format_number, format_tl


class MakbuzPDF(BasePDF):
    def __init__(
        self,
        clinic_name="Makro Ortodonti",
        clinic_phone="",
        clinic_email="",
        document_code="",
        footer_note="",
    ):
        super().__init__()
        self.clinic_name = clinic_name
        self.clinic_phone = clinic_phone
        self.clinic_email = clinic_email
        self.document_code = document_code
        self.footer_note = footer_note

    def header(self):
        contacts = [value for value in (self.clinic_phone, self.clinic_email) if value]
        contacts_text = "  |  ".join(contacts) or "Ortodonti laboratuvarı"
        self.draw_header_banner(
            clinic_name=self.clinic_name,
            contacts_text=contacts_text,
            document_title="AYLIK HESAP ÖZETİ",
            subtitle=self.document_code,
        )

    def footer(self):
        base_note = "Bilgilendirme amaçlıdır; resmi fatura veya makbuz değildir."
        if self.footer_note:
            base_note = f"{base_note} | {self.footer_note[:65]}"
        self.draw_footer_bar(footer_text=base_note)

    def add_summary(self, makbuz, doctor_name):
        y = self.get_y()
        self.set_fill_color(*self.SURFACE)
        self.set_draw_color(*self.LINE)
        self.rect(12, y, 186, 24, style="DF")

        self.set_xy(18, y + 5)
        self.set_font(self.default_font, "B", 7)
        self.set_text_color(*self.AQUA_DARK)
        self.cell(90, 5, "HESAP ÖZETİ GÖNDERİLEN DOKTOR")
        self.set_xy(18, y + 11)
        self.set_font(self.default_font, "B", 11)
        self.set_text_color(*self.INK)
        self.cell(90, 6, doctor_name[:48])

        period = f"{MONTH_NAMES[makbuz.month]} {makbuz.year}"
        self.set_xy(118, y + 5)
        self.set_font(self.default_font, "", 6.7)
        self.set_text_color(*self.MUTED)
        self.cell(35, 5, "Dönem")
        self.set_font(self.default_font, "B", 6.7)
        self.set_text_color(*self.INK)
        self.cell(33, 5, period, align="R")

        self.set_xy(118, y + 11)
        self.set_font(self.default_font, "", 6.7)
        self.set_text_color(*self.MUTED)
        self.cell(35, 5, "İş emri sayısı")
        self.set_font(self.default_font, "B", 6.7)
        self.set_text_color(*self.INK)
        self.cell(33, 5, str(makbuz.work_order_count), align="R")

        self.set_xy(118, y + 17)
        self.set_font(self.default_font, "", 6.7)
        self.set_text_color(*self.MUTED)
        self.cell(35, 5, "Düzenlenme tarihi")
        self.set_font(self.default_font, "B", 6.7)
        self.set_text_color(*self.INK)
        self.cell(33, 5, makbuz.generated_at.strftime("%d.%m.%Y"), align="R")

        self.set_y(y + 30)

    # Tarih, hasta, kalem, kalem tutarı, iş toplamı. Aparey ve ekstra işlemler
    # tek listede, kalem kalem yazılır (doktor için ayrı sütunlar kafa karıştırıyordu).
    TABLE_WIDTHS = (20, 38, 84, 22, 22)

    def _table_header(self):
        labels = ("Tarih", "Hasta", "İşlem", "Tutar (₺)", "İş toplamı (₺)")
        self.set_fill_color(*self.INK)
        self.set_text_color(255, 255, 255)
        self.set_font(self.default_font, "B", 7)
        for width, label in zip(self.TABLE_WIDTHS, labels):
            align = "R" if "(₺)" in label else "L"
            self.cell(width, 8, label, border=0, fill=True, align=align)
        self.ln()

    def add_items_table(self, work_orders):
        from app.services.work_order_items import line_items

        self.set_font(self.default_font, "B", 9)
        self.set_text_color(*self.AQUA_DARK)
        self.cell(0, 7, "İŞ EMİRLERİ", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self._table_header()
        widths = self.TABLE_WIDTHS
        line_h = 4.6
        for index, wo in enumerate(sorted(work_orders, key=lambda w: (w.work_date, w.id or 0))):
            lines = line_items(wo)
            patient = wo.patient_name + (" (tamir/garanti)" if wo.is_remake else "")
            self.set_font(self.default_font, "", 7.2)
            name_lines = self.multi_cell(widths[1] - 2, line_h, patient, dry_run=True, output=MethodReturnValue.LINES)
            row_h = max(8.0, line_h * max(len(lines), len(name_lines)) + 3.2)

            if self.get_y() + row_h > 262:
                self.add_page()
                self._table_header()
                self.set_font(self.default_font, "", 7.2)

            x0, y0 = self.l_margin, self.get_y()
            self.set_fill_color(*(self.SURFACE if index % 2 == 0 else (255, 255, 255)))
            self.rect(x0, y0, sum(widths), row_h, style="F")
            self.set_text_color(*self.INK)

            self.set_xy(x0, y0 + 1.6)
            self.cell(widths[0], line_h, wo.work_date.strftime("%d.%m.%Y"))
            self.set_xy(x0 + widths[0], y0 + 1.6)
            self.multi_cell(widths[1] - 2, line_h, patient, align="L")

            item_x = x0 + widths[0] + widths[1]
            for line_no, item in enumerate(lines):
                y = y0 + 1.6 + line_no * line_h
                self.set_xy(item_x, y)
                self.set_text_color(*(self.MUTED if item.is_adjustment else self.INK))
                self.cell(widths[2] - 2, line_h, self.fit_text(f"• {item.name}", widths[2] - 3))
                self.cell(widths[3], line_h, f"{format_number(item.amount)}", align="R")
            self.set_text_color(*self.INK)
            self.set_font(self.default_font, "B", 7.2)
            self.set_xy(item_x + widths[2] + widths[3], y0 + 1.6)
            self.cell(widths[4], line_h, f"{format_number(wo.total_price)}", align="R")
            self.set_font(self.default_font, "", 7.2)

            self.set_draw_color(*self.LINE)
            self.line(x0, y0 + row_h, x0 + sum(widths), y0 + row_h)
            self.set_y(y0 + row_h)

    def add_totals(self, makbuz, statement):
        required_height = 48 + len(statement.previous_periods) * 8
        if self.get_y() + required_height > 266:
            self.add_page()
        self.ln(4)

        self.set_font(self.default_font, "B", 9)
        self.set_text_color(*self.AQUA_DARK)
        self.cell(0, 7, "BAKİYE DÖKÜMÜ", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        x_label = 112
        carried_forward_balance = statement.previous_balance
        if makbuz.party and makbuz.party.previous_balance_outstanding > 0:
            carried_forward_balance += makbuz.party.previous_balance_outstanding

        rows = [("Bu dönem işlem toplamı", f"{format_tl(makbuz.grand_total)}", False)]
        if carried_forward_balance > 0:
            rows.append(("Devreden borç", f"{format_tl(carried_forward_balance)}", False))
        if statement.current_collected > 0:
            rows.append(("Bu dönem tahsil edilen", f"-{format_tl(statement.current_collected)}", False))
            rows.append(("Bu dönem kalan", f"{format_tl(statement.current_outstanding)}", True))
        for label, value, bold in rows:
            self.set_x(x_label)
            self.set_font(self.default_font, "B" if bold else "", 8)
            self.set_text_color(*self.MUTED if not bold else self.INK)
            self.cell(51, 7, label, align="R")
            self.set_text_color(*self.INK)
            self.cell(35, 7, value, align="R")
            self.ln()

        if statement.previous_periods:
            self.ln(2)
            self.set_fill_color(*self.SKY_PALE)
            self.set_text_color(*self.INK)
            self.set_font(self.default_font, "B", 7.5)
            self.cell(48, 8, "Önceki açık dönem", fill=True)
            self.cell(46, 8, "Dönem toplamı", fill=True, align="R")
            self.cell(46, 8, "Tahsil edilen", fill=True, align="R")
            self.cell(46, 8, "Kalan", fill=True, align="R")
            self.ln()
            for period in statement.previous_periods:
                self.set_font(self.default_font, "", 7.5)
                self.set_text_color(*self.INK)
                self.cell(48, 7, period.period_label)
                self.cell(46, 7, f"{format_tl(period.original_total)}", align="R")
                self.cell(46, 7, f"-{format_tl(period.collected)}", align="R")
                self.set_font(self.default_font, "B", 7.5)
                self.cell(46, 7, f"{format_tl(period.outstanding)}", align="R")
                self.ln()

        self.ln(3)
        self.set_x(112)
        self.set_fill_color(*self.AQUA_DARK)
        self.set_text_color(255, 255, 255)
        self.set_font(self.default_font, "B", 10)
        self.cell(51, 11, "TOPLAM AÇIK BAKİYE", fill=True, align="R")
        self.cell(35, 11, f"{format_tl(statement.total_due)}", fill=True, align="R")
        self.ln()


def generate_makbuz_pdf(makbuz, work_orders) -> bytes:
    from app.extensions import db
    from app.models.models import Settings
    from app.services.makbuz_account_service import account_statement

    def get_setting(key, default=""):
        value = db.session.execute(db.select(Settings.value).where(Settings.key == key)).scalar_one_or_none()
        return value or default

    prefix = get_setting("invoice_prefix", "MKR").strip() or "MKR"
    footer_note = get_setting("invoice_footer_text", "").strip()
    doc_code = f"{prefix}-{makbuz.year}{makbuz.month:02d}-{makbuz.id or 0:04d}"

    pdf = MakbuzPDF(
        clinic_name=get_setting("clinic_name", "Makro Ortodonti"),
        clinic_phone=get_setting("clinic_phone"),
        clinic_email=get_setting("clinic_email"),
        document_code=doc_code,
        footer_note=footer_note,
    )
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.add_summary(makbuz, makbuz.party.name if makbuz.party else "Bilinmeyen doktor")
    pdf.add_items_table(work_orders)
    pdf.add_totals(makbuz, account_statement(makbuz))

    output = pdf.output()
    return bytes(output) if isinstance(output, (bytes, bytearray)) else str(output).encode("latin-1", errors="ignore")
