"""SMTP yapılandırması (ayarlar ekranından okunur).

Not: Eski fatura e-postası gönderimi kaldırıldı; Aylık Hesap Özeti yalnızca
WhatsApp ile iletilir. SMTP ayarları ileride e-posta gönderimi için saklanır.
"""

from app.extensions import db
from app.models.models import Settings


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
