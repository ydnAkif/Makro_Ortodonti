"""Arka plan görevleri.

Aylık işler belirli bir dakikaya değil "bu ay yapıldı mı?" kaydına bağlıdır:
uygulama ayın 1'inde kapalı olsa bile açıldığında telafi görevi (15 dakikada
bir) eksik kalanları tamamlar.

- Önceki ayın hesap özeti taslakları: ay içinde bir kez.
- Otomatik WhatsApp gönderimi (ayar açık + bağlı): ayın ilk
  AUTO_SEND_WINDOW_DAYS günü içinde bir kez; daha geç toplu gönderim yapılmaz.
- Ödeme hatırlatıcı (ayar açık + bağlı): her gün 10:00'dan sonra bir kez.
- Yedek: son yedek YEDEK_MAX_AGE_HOURS saatten eskiyse.
"""

import logging
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.engine import CursorResult

from app.constants import MONTH_NAMES, VAT_RATE
from app.services.formatting import format_tl

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _rowcount(result: Any) -> int:
    """DML (UPDATE/DELETE) sonucundan etkilenen satır sayısını döndürür.

    SQLAlchemy 2.1 tip ipuçlarında ``Result`` sınıfı ``rowcount`` içermiyor;
    gerçek çalışma zamanı nesnesi ise ``CursorResult``'tur.
    """
    return cast(CursorResult, result).rowcount


SETTINGS_KEY = "makbuz_auto_run_date"
AUTO_SEND_RUN_KEY = "makbuz_auto_send_run_date"
AUTO_SEND_TOGGLE_KEY = "whatsapp_auto_send_makbuz"
REMINDER_RUN_KEY = "payment_reminder_run_date"
AUTO_SEND_WINDOW_DAYS = 7
BACKUP_MAX_AGE_HOURS = 26
CATCH_UP_INTERVAL_MINUTES = 15
PAYMENT_REMINDER_TOGGLE_KEY = "whatsapp_payment_reminders"
# Hatırlatma günleri Ayarlar > Hatırlatma ve uyarılar bölümündedir (settings_service.NUMBER_SETTINGS).


def _previous_month(today: date) -> tuple[int, int]:
    first_of_this_month = today.replace(day=1)
    last_day_of_prev_month = first_of_this_month - timedelta(days=1)
    return last_day_of_prev_month.year, last_day_of_prev_month.month


def _claim_todays_run(key: str = SETTINGS_KEY, description: str | None = None, token: str | None = None) -> bool:
    """Atomically mark this period (default: today) as run so the job executes once.

    `token` dönem anahtarıdır: günlük işler için "YYYY-MM-DD", aylık işler
    için "YYYY-MM".
    """
    from app.extensions import db
    from app.models.models import Settings

    today_str = token or date.today().isoformat()

    row = db.session.execute(db.select(Settings).where(Settings.key == key)).scalar_one_or_none()
    if row is None:
        db.session.add(
            Settings(
                key=key,
                value="",
                description=description or "Otomatik makbuz taslağı üretiminin en son çalıştığı gün (YYYY-MM-DD)",
            )
        )
        db.session.commit()

    result = db.session.execute(
        db.update(Settings).where(Settings.key == key, Settings.value != today_str).values(value=today_str)
    )
    db.session.commit()
    return _rowcount(result) == 1


def auto_send_enabled() -> bool:
    """Read the auto-send toggle from Settings (default: off)."""
    from app.extensions import db
    from app.models.models import Settings

    value = db.session.execute(
        db.select(Settings.value).where(Settings.key == AUTO_SEND_TOGGLE_KEY)
    ).scalar_one_or_none()
    return value == "true"


def payment_reminders_enabled() -> bool:
    """Read the overdue-payment-reminder toggle from Settings (default: off)."""
    from app.extensions import db
    from app.models.models import Settings

    value = db.session.execute(
        db.select(Settings.value).where(Settings.key == PAYMENT_REMINDER_TOGGLE_KEY)
    ).scalar_one_or_none()
    return value == "true"


def _generate_monthly_drafts(app) -> None:
    with app.app_context():
        today = date.today()
        if not _claim_todays_run(token=today.strftime("%Y-%m")):
            return

        from app.extensions import db
        from app.models.models import Party, WorkOrder, Makbuz
        from app.services.makbuz_service import generate_makbuz
        from sqlalchemy import extract

        year, month = _previous_month(today)

        party_ids = (
            db.session.execute(
                db.select(WorkOrder.party_id)
                .join(Party, WorkOrder.party_id == Party.id)
                .where(
                    extract("year", WorkOrder.work_date) == year,
                    extract("month", WorkOrder.work_date) == month,
                    Party.is_active.is_(True),
                )
                .distinct()
            )
            .scalars()
            .all()
        )

        created = 0
        for party_id in party_ids:
            existing = db.session.execute(
                db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
            ).scalar_one_or_none()
            if existing:
                continue
            try:
                party = db.session.get(Party, party_id)
                vat_app = bool(party and party.applies_kdv)
                generate_makbuz(
                    party_id,
                    year,
                    month,
                    vat_applied=vat_app,
                    vat_rate=VAT_RATE if vat_app else Decimal("0.00"),
                )
                db.session.commit()
                created += 1
            except ValueError:
                db.session.rollback()

        logger.info(
            "Otomatik makbuz taslağı üretimi tamamlandı: %s doktor, dönem %s-%02d",
            created,
            year,
            month,
        )

        from app.services.einvoice_service import auto_mode, period_summaries, prepare_many

        if auto_mode() == "monthly":
            prepared, skipped = prepare_many(period_summaries(year, month))
            db.session.commit()
            logger.info("Ay sonu fatura taslakları: %s hazırlandı, %s atlandı", prepared, len(skipped))


def _auto_send_monthly_makbuzlar(app) -> None:
    """Ayın 1'inde yalnızca önceki aya ait iş emirlerinin makbuzlarını gönderir."""
    with app.app_context():
        today = date.today()
        if today.day > AUTO_SEND_WINDOW_DAYS:
            return
        if not auto_send_enabled():
            return

        from app.services.whatsapp_service import WhatsAppService

        if not WhatsAppService.get_status()["connected"]:
            logger.warning(
                "Otomatik makbuz gönderimi atlandı: WhatsApp bağlı değil. "
                "Taslaklar WhatsApp sayfasından elle gönderilebilir."
            )
            return

        from app.extensions import db
        from app.models.models import Makbuz, MakbuzSendLog, Party, WorkOrder
        from app.services.makbuz_service import generate_makbuz
        from sqlalchemy import extract

        year, month = _previous_month(today)
        makbuzlar = (
            db.session.execute(
                db.select(Makbuz)
                .join(Party, Makbuz.party_id == Party.id)
                .where(
                    Makbuz.year == year,
                    Makbuz.month == month,
                    Makbuz.status == Makbuz.STATUS_DRAFT,
                    Party.is_active.is_(True),
                    Party.phone.isnot(None),
                    Party.phone != "",
                    db.exists().where(
                        WorkOrder.party_id == Makbuz.party_id,
                        extract("year", WorkOrder.work_date) == year,
                        extract("month", WorkOrder.work_date) == month,
                    ),
                )
            )
            .scalars()
            .all()
        )

        if not makbuzlar:
            logger.info("Otomatik makbuz gönderimi: döneme ait iş emri yok (%s-%02d).", year, month)
            return

        from app.services.dispatch_service import claim_dispatch, finish_dispatch

        period = f"{year}-{month:02d}"
        if not claim_dispatch(period):
            return

        try:
            makbuz_ids = []
            for makbuz in makbuzlar:
                refreshed = generate_makbuz(
                    makbuz.party_id,
                    year,
                    month,
                    vat_applied=makbuz.vat_applied,
                    vat_rate=makbuz.vat_rate,
                )
                makbuz_ids.append(refreshed.id)
            db.session.commit()

            from app.services.makbuz_send_queue import MakbuzSendQueue

            started, message = MakbuzSendQueue.start_batch(
                list(makbuz_ids), triggered_by=MakbuzSendLog.TRIGGER_SCHEDULER
            )
            if started:
                logger.info("Otomatik makbuz gönderimi başlatıldı: %s", message)
            else:
                finish_dispatch(period, False, message)
                logger.warning("Otomatik makbuz gönderimi başlatılamadı: %s", message)
        except Exception:
            db.session.rollback()
            finish_dispatch(period, False, "Gönderim hazırlanamadı; sonraki denetimde yeniden denenecek.")
            logger.exception("Aylık gönderim hazırlanamadı: %s", period)


def _send_payment_reminders(app) -> None:
    """Vadesi geçmiş (gönderilmiş, ödenmemiş, eşik gün sayısını aşan) makbuzlar
    için WhatsApp üzerinden tek satırlık hatırlatma gönderir. Ayar kapalıysa
    veya WhatsApp bağlı değilse hiçbir şey yapmaz. Aynı makbuza
    "reminder_cooldown_days" ayarı içinde ikinci bir hatırlatma göndermez —
    MakbuzSendLog geçmişine bakarak kontrol eder, ayrı bir tabloya gerek yok.
    """
    with app.app_context():
        if not payment_reminders_enabled():
            return

        from app.services.whatsapp_service import WhatsAppService

        if not WhatsAppService.get_status()["connected"]:
            logger.info("Ödeme hatırlatıcı atlandı: WhatsApp bağlı değil.")
            return
        if not _claim_todays_run(REMINDER_RUN_KEY, "Ödeme hatırlatıcısının en son çalıştığı gün (YYYY-MM-DD)"):
            return

        import time as time_module

        from app.extensions import db
        from app.models.models import Makbuz, MakbuzSendLog, Party

        today = date.today()
        from app.services.settings_service import get_int_setting

        threshold_datetime = datetime.now() - timedelta(days=get_int_setting("reminder_after_days"))
        cooldown_cutoff = datetime.now() - timedelta(days=get_int_setting("reminder_cooldown_days"))

        candidates = (
            db.session.execute(
                db.select(Makbuz)
                .join(Party, Makbuz.party_id == Party.id)
                .where(
                    Makbuz.status == Makbuz.STATUS_SENT,
                    Makbuz.sent_at.isnot(None),
                    Makbuz.sent_at <= threshold_datetime,
                    Party.is_active.is_(True),
                    Party.phone.isnot(None),
                    Party.phone != "",
                )
            )
            .scalars()
            .all()
        )

        sent_count = 0
        for makbuz in candidates:
            if makbuz.outstanding_amount <= 0:
                continue

            already_reminded = db.session.execute(
                db.select(MakbuzSendLog.id)
                .where(
                    MakbuzSendLog.makbuz_id == makbuz.id,
                    MakbuzSendLog.triggered_by == MakbuzSendLog.TRIGGER_REMINDER,
                    MakbuzSendLog.created_at >= cooldown_cutoff,
                )
                .limit(1)
            ).scalar_one_or_none()
            if already_reminded is not None:
                continue

            party = makbuz.party
            message = (
                f"Sayın {party.display_name}, {MONTH_NAMES[makbuz.month]} {makbuz.year} dönemine ait "
                f"{format_tl(makbuz.outstanding_amount)} tutarındaki bakiyeniz henüz tahsil edilmemiş görünüyor. "
                "Bilginize sunarız."
            )
            result = WhatsAppService.send_message(party.phone, message)
            db.session.add(
                MakbuzSendLog(
                    batch_id=f"reminder-{today.isoformat()}",
                    makbuz_id=makbuz.id,
                    party_id=makbuz.party_id,
                    doctor_name=party.display_name,
                    phone=party.phone,
                    year=makbuz.year,
                    month=makbuz.month,
                    success=result["success"],
                    message=result["message"],
                    triggered_by=MakbuzSendLog.TRIGGER_REMINDER,
                )
            )
            db.session.commit()
            if result["success"]:
                sent_count += 1
            time_module.sleep(3)

        logger.info(
            "Ödeme hatırlatıcı tamamlandı: %s makbuz kontrol edildi, %s hatırlatma gönderildi.",
            len(candidates),
            sent_count,
        )


def _purge_old_login_attempts(app) -> None:
    """30 günden eski LoginAttempt kayıtlarını siler (tablo büyümesini önler)."""
    with app.app_context():
        from datetime import timedelta
        from app.extensions import db
        from app.models.models import LoginAttempt

        cutoff = date.today() - timedelta(days=30)
        try:
            result = db.session.execute(db.delete(LoginAttempt).where(LoginAttempt.created_at < cutoff))
            db.session.commit()
            logger.info("LoginAttempt temizliği: %s kayıt silindi (>30 gün).", _rowcount(result))
        except Exception as exc:
            db.session.rollback()
            logger.warning("LoginAttempt temizliği başarısız: %s", exc)


def _purge_old_audit_logs(app) -> None:
    """AuditLog tablosunu AUDIT_RETENTION_DAYS kadar eski kayıtlardan temizler."""
    with app.app_context():
        from datetime import timedelta, datetime, timezone
        from app.extensions import db
        from app.models.models import AuditLog

        days = int(app.config.get("AUDIT_RETENTION_DAYS", 3650))
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
        try:
            result = db.session.execute(db.delete(AuditLog).where(AuditLog.occurred_at < cutoff))
            db.session.commit()
            logger.info("AuditLog temizliği: %s kayıt silindi (%s günden eski).", _rowcount(result), days)
        except Exception as exc:
            db.session.rollback()
            logger.warning("AuditLog temizliği başarısız: %s", exc)


def _refresh_daily_exchange_rate(app) -> None:
    """Her gün 08:30'da güncel EUR/TRY ve USD/TRY döviz kurunu çeker."""
    with app.app_context():
        from app.services.exchange_service import fetch_and_store_rate

        try:
            rate = fetch_and_store_rate()
            logger.info("Günlük döviz kuru güncellendi: %s", rate)
        except Exception as exc:
            logger.warning("Günlük döviz kuru güncellemesi başarısız: %s", exc)


def _catch_up(app) -> None:
    """Uygulama kapalıyken kaçırılan görevleri tamamlar (her görev kendini korur)."""
    for job in (_generate_monthly_drafts, _auto_send_monthly_makbuzlar):
        try:
            job(app)
        except Exception:
            logger.exception("Telafi görevi başarısız: %s", job.__name__)
    if datetime.now().hour >= 10:
        try:
            _send_payment_reminders(app)
        except Exception:
            logger.exception("Telafi görevi başarısız: ödeme hatırlatıcı")
    with app.app_context():
        from app.services.backup_service import create_backup, latest_backup_time

        last = latest_backup_time()
        if last is None or datetime.now() - last > timedelta(hours=BACKUP_MAX_AGE_HOURS):
            try:
                create_backup()
                logger.info("Kaçırılan gece yedeği telafi edildi.")
            except Exception:
                logger.exception("Telafi yedeği alınamadı")

        try:
            from app.services.notification_service import refresh_notifications

            refresh_notifications()
        except Exception:
            from app.extensions import db

            db.session.rollback()
            logger.exception("Bildirim denetimi başarısız")


def init_scheduler(app) -> None:
    """Start the background scheduler once per running process."""
    global _scheduler
    if _scheduler is not None:
        return
    if app.testing or not app.config.get("SCHEDULER_ENABLED", True):
        return
    # Werkzeug'un debug reloader'ı ana süreci bir kez, alt süreci bir kez başlatır;
    # yalnızca gerçekten sunum yapan (child) süreçte başlat.
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return

    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(
        _refresh_daily_exchange_rate,
        trigger="cron",
        hour=8,
        minute=30,
        args=[app],
        id="daily_exchange_rate_refresh",
        replace_existing=True,
    )
    scheduler.add_job(
        _generate_monthly_drafts,
        trigger="cron",
        day=1,
        hour=6,
        minute=0,
        args=[app],
        id="makbuz_monthly_drafts",
        replace_existing=True,
    )
    scheduler.add_job(
        _auto_send_monthly_makbuzlar,
        trigger="cron",
        day=1,
        hour=9,
        minute=30,
        args=[app],
        id="makbuz_monthly_auto_send",
        replace_existing=True,
    )

    scheduler.add_job(
        _send_payment_reminders,
        trigger="cron",
        hour=10,
        minute=0,
        args=[app],
        id="daily_payment_reminders",
        replace_existing=True,
    )

    from app.services.backup_service import scheduled_backup

    scheduler.add_job(
        scheduled_backup,
        trigger="cron",
        hour=2,
        minute=0,
        args=[app],
        id="nightly_db_backup",
        replace_existing=True,
    )

    # LoginAttempt tablosu büyümeye devam eder, haftalık temizle.
    scheduler.add_job(
        _purge_old_login_attempts,
        trigger="cron",
        day_of_week="sun",
        hour=3,
        minute=0,
        args=[app],
        id="weekly_login_attempt_purge",
        replace_existing=True,
    )

    # AuditLog tablosu sınırsız büyür, aylık temizle.
    scheduler.add_job(
        _purge_old_audit_logs,
        trigger="cron",
        day=1,
        hour=3,
        minute=30,
        args=[app],
        id="monthly_audit_log_purge",
        replace_existing=True,
    )

    # WhatsApp oturumunun açılmasına zaman tanımak için ilk telafi 90 sn sonra.
    scheduler.add_job(
        _catch_up,
        trigger="interval",
        minutes=CATCH_UP_INTERVAL_MINUTES,
        next_run_time=datetime.now() + timedelta(seconds=90),
        args=[app],
        id="catch_up_missed_jobs",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )

    scheduler.start()
    _scheduler = scheduler
    logger.info(
        "Zamanlayıcı başlatıldı: her gün 08:30 döviz kuru, ayın 1'i 06:00 özet senkronizasyonu, "
        "09:30 otomatik gönderim (ayar açıksa), her gün 10:00 ödeme hatırlatıcı "
        "(ayar açıksa), her gece 02:00 yedekleme, "
        "Pazar 03:00 login kayıtları temizliği, ayın 1'i 03:30 audit log temizliği."
    )
