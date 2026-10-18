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
    """Ayarlar ekranındaki değerler; boş olanlar için .env (SMTP_*) değerleri kullanılır."""
    from flask import current_app

    env = current_app.config
    config: dict = {"password_error": False}
    for key, default in [
        ("smtp_server", env.get("SMTP_SERVER") or "smtp.gmail.com"),
        ("smtp_port", str(env.get("SMTP_PORT") or "587")),
        ("smtp_username", env.get("SMTP_USERNAME") or ""),
        ("smtp_password", ""),
    ]:
        val = db.session.execute(db.select(Settings.value).where(Settings.key == key)).scalar_one_or_none()

        if key == "smtp_password":
            if val:
                from app.services.security_service import decrypt_value

                try:
                    val = decrypt_value(val)
                except ValueError:
                    # ENCRYPTION_KEY değişmiş veya kayıt bozuk: çökme yerine anlaşılır uyarı.
                    logger.warning("Kayıtlı SMTP şifresi çözülemedi")
                    config["password_error"] = True
                    val = ""
            val = val or env.get("SMTP_PASSWORD") or ""

        config[key] = val or default
    return config


def smtp_error_message(exc: Exception, server: str) -> str:
    """SMTP hatasını kullanıcının anlayacağı Türkçe açıklamaya çevirir."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if "gmail" in server or "google" in server:
            return (
                "Gmail kullanıcı adı/şifreyi kabul etmedi. Gmail normal hesap şifresiyle gönderim yapmaz: "
                "Google Hesabı → Güvenlik → 2 Adımlı Doğrulama açık olmalı, ardından 'Uygulama şifreleri' "
                "bölümünden 16 haneli şifre oluşturup Ayarlar'daki Şifre alanına girin."
            )
        return "E-posta sunucusu kullanıcı adı veya şifreyi kabul etmedi. Bilgileri ve sağlayıcınızın SMTP izinlerini kontrol edin."
    if isinstance(exc, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError)) or (
        isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException)
    ):
        return (
            f"{server} sunucusuna bağlanılamadı. Sunucu adını ve portu kontrol edin "
            "(Gmail/Outlook için 587, SSL kullanan sağlayıcılar için 465) ve internet bağlantısını doğrulayın."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "Alıcı e-posta adresi sunucu tarafından reddedildi; adresi kontrol edin."
    return f"E-posta gönderilemedi: {exc}"


def _settings() -> tuple[dict | None, str]:
    cfg = get_smtp_config()
    user = (cfg.get("smtp_username") or "").strip()
    server = (cfg.get("smtp_server") or "smtp.gmail.com").strip()
    password = (cfg.get("smtp_password") or "").strip()
    if "gmail" in server or "google" in server:
        # Google uygulama şifresi "abcd efgh ijkl mnop" biçiminde gösterilir; boşluklar şifreye dahil değildir.
        password = password.replace(" ", "")
    try:
        port = int(cfg.get("smtp_port") or 587)
    except (ValueError, TypeError):
        port = 587
    if cfg.get("password_error") and not password:
        return (
            None,
            "Kayıtlı e-posta şifresi okunamadı (şifreleme anahtarı değişmiş olabilir). Ayarlar'da şifreyi yeniden girin.",
        )
    if not user or not password:
        return None, "SMTP e-posta ayarları (kullanıcı adı / şifre) yapılandırılmamış."
    return {"user": user, "password": password, "server": server, "port": port}, ""


def _deliver(msg: EmailMessage, smtp: dict) -> None:
    if smtp["port"] == 465:
        with smtplib.SMTP_SSL(smtp["server"], smtp["port"], timeout=15) as server:
            server.login(smtp["user"], smtp["password"])
            server.send_message(msg)
        return
    with smtplib.SMTP(smtp["server"], smtp["port"], timeout=15) as server:
        server.ehlo()
        if smtp["port"] in (587, 25):
            server.starttls()
            server.ehlo()
        server.login(smtp["user"], smtp["password"])
        server.send_message(msg)


def send_test_email(to_address: str) -> tuple[bool, str]:
    """Ayarları doğrulamak için kısa bir deneme e-postası gönderir."""
    smtp, error = _settings()
    if smtp is None:
        return False, error
    to_address = (to_address or "").strip() or smtp["user"]
    from app.services.settings_service import get_clinic_identity

    clinic = get_clinic_identity()
    msg = EmailMessage()
    msg["Subject"] = f"{clinic['clinic_name']} - deneme e-postası"
    msg["From"] = smtp["user"]
    msg["To"] = to_address
    msg.set_content("Bu bir deneme e-postasıdır. E-posta ayarlarınız doğru çalışıyor.")
    try:
        _deliver(msg, smtp)
        return True, f"Deneme e-postası {to_address} adresine gönderildi."
    except Exception as exc:
        logger.warning("Deneme e-postası başarısız: %s", exc)
        return False, smtp_error_message(exc, smtp["server"])


def send_makbuz_email(makbuz_id: int) -> tuple[bool, str]:
    """Send a doctor's monthly account statement PDF via configured SMTP."""
    makbuz = db.session.get(Makbuz, makbuz_id)
    if not makbuz or not makbuz.party:
        return False, "Hesap özeti veya doktor bulunamadı."

    party = makbuz.party
    if not party.email or not party.email.strip():
        return False, f"{party.display_name} için kayıtlı e-posta adresi bulunmuyor."

    smtp, error = _settings()
    if smtp is None:
        return False, error

    from app.services.makbuz_pdf_service import generate_makbuz_pdf
    from app.services.makbuz_service import get_work_orders_for_period
    from app.services.settings_service import get_clinic_identity

    clinic = get_clinic_identity()
    work_orders = get_work_orders_for_period(makbuz.party_id, makbuz.year, makbuz.month)
    pdf_bytes = generate_makbuz_pdf(makbuz, work_orders)

    period_label = f"{MONTH_NAMES[makbuz.month]} {makbuz.year}"
    msg = EmailMessage()
    msg["Subject"] = f"{clinic['clinic_name']} - {period_label} Aylık Hesap Özeti"
    msg["From"] = smtp["user"]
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
        _deliver(msg, smtp)
        return True, f"Hesap özeti {party.email} adresine e-posta ile gönderildi."
    except Exception as exc:
        logger.warning("E-posta gönderimi başarısız (%s): %s", party.email, exc)
        return False, smtp_error_message(exc, smtp["server"])
