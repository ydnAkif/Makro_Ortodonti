"""SMTP yapılandırması ve Aylık Hesap Özeti e-posta gönderimi."""

from email.message import EmailMessage
import logging
import smtplib

from app.constants import MONTH_NAMES
from app.extensions import db
from app.models.models import Makbuz, Settings
from app.services.formatting import format_tl

logger = logging.getLogger(__name__)


def get_smtp_config() -> dict:
    config = {}
    for key, default in [
        ("smtp_server", "smtp.gmail.com"),
        ("smtp_port", "587"),
        ("smtp_username", ""),
        ("smtp_password", ""),
    ]:
        val = db.session.execute(db.select(Settings.value).where(Settings.key == key)).scalar_one_or_none()

        if key == "smtp_password" and val:
            from app.services.security_service import decrypt_value

            val = decrypt_value(val)

        config[key] = val or default
    return config


def send_makbuz_email(makbuz_id: int) -> tuple[bool, str]:
    """Send a doctor's monthly account statement PDF via configured SMTP."""
    makbuz = db.session.get(Makbuz, makbuz_id)
    if not makbuz or not makbuz.party:
        return False, "Hesap özeti veya doktor bulunamadı."

    party = makbuz.party
    if not party.email or not party.email.strip():
        return False, f"{party.display_name} için kayıtlı e-posta adresi bulunmuyor."

    smtp_cfg = get_smtp_config()
    smtp_user = (smtp_cfg.get("smtp_username") or "").strip()
    smtp_pass = (smtp_cfg.get("smtp_password") or "").strip()
    smtp_server = (smtp_cfg.get("smtp_server") or "smtp.gmail.com").strip()
    try:
        smtp_port = int(smtp_cfg.get("smtp_port") or 587)
    except (ValueError, TypeError):
        smtp_port = 587

    if not smtp_user or not smtp_pass:
        return False, "SMTP e-posta ayarları (kullanıcı adı / şifre) yapılandırılmamış."

    from app.services.makbuz_pdf_service import generate_makbuz_pdf
    from app.services.makbuz_service import get_work_orders_for_period
    from app.services.settings_service import get_clinic_identity

    clinic = get_clinic_identity()
    work_orders = get_work_orders_for_period(makbuz.party_id, makbuz.year, makbuz.month)
    pdf_bytes = generate_makbuz_pdf(makbuz, work_orders)

    period_label = f"{MONTH_NAMES[makbuz.month]} {makbuz.year}"
    msg = EmailMessage()
    msg["Subject"] = f"{clinic['clinic_name']} - {period_label} Aylık Hesap Özeti"
    msg["From"] = smtp_user
    msg["To"] = party.email.strip()
    msg.set_content(
        f"Sayın {party.display_name},\n\n"
        f"{period_label} dönemine ait aylık hesap özetiniz ({format_tl(makbuz.grand_total)}) ekte yer almaktadır.\n"
        "Bu belge bilgilendirme amaçlıdır; resmi fatura veya makbuz yerine geçmez.\n\n"
        f"İyi çalışmalar dileriz,\n{clinic['clinic_name']}"
    )

    filename = f"aylik_hesap_ozeti_{makbuz.year}_{makbuz.month:02d}.pdf"
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=filename)

    try:
        with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
            server.ehlo()
            if smtp_port in (587, 25):
                server.starttls()
                server.ehlo()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True, f"Hesap özeti {party.email} adresine e-posta ile gönderildi."
    except Exception as exc:
        logger.warning("E-posta gönderimi başarısız (%s): %s", party.email, exc)
        return False, f"E-posta gönderilemedi: {exc}"
