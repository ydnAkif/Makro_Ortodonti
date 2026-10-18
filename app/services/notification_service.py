"""Kalıcı ve tekilleştirilmiş uyarılar; ağ isteği veya mesaj gönderimi yapmaz."""

from datetime import date, datetime, timedelta

from app.extensions import db
from app.models.models import MakbuzSendLog, Notification, NotificationRead, Settings
from app.services.backup_service import latest_backup_time
from app.services.cashflow_service import build_cashflow
from app.services.exchange_service import get_rate_health
from app.models.models import Makbuz, Party, WorkOrder
from app.services.settings_service import get_int_setting
from app.services.whatsapp_service import WhatsAppService


def refresh_notifications(today: date | None = None) -> None:
    today = today or date.today()
    signals: dict[str, tuple[str, str, str]] = {}
    status = WhatsAppService.get_status()
    if not status["connected"] and not status["connecting"]:
        signals["whatsapp:disconnected"] = (
            "whatsapp",
            "WhatsApp oturumu bağlı değil; hesap özetleri gönderilemiyor",
            "/whatsapp/",
        )
    # Her doktor/dönemin yalnız son denemesi geçerlidir; başarılı yeniden gönderim uyarıyı kapatır.
    logs = db.session.scalars(db.select(MakbuzSendLog).order_by(MakbuzSendLog.id.desc()))
    seen = set()
    for log in logs:
        identity = (log.party_id, log.year, log.month)
        if identity in seen:
            continue
        seen.add(identity)
        if not log.success:
            signals[f"send:{log.id}"] = (
                "whatsapp",
                f"{log.doctor_name}: hesap özeti gönderilemedi",
                f"/makbuzlar/kapanis?year={log.year}&month={log.month}",
            )
    # Tek özet uyarı: doktor başına ayrı satır, 200+ doktorda paneli boğuyordu.
    overdue = build_cashflow(today).overdue_party_ids
    if overdue:
        signals["overdue:summary"] = (
            "overdue",
            f"{len(overdue)} doktorun {get_int_setting('overdue_alert_days')} günü aşan borcu var",
            "/reports/cashflow#debtors",
        )
    backup = latest_backup_time()
    if backup is None or datetime.now() - backup > timedelta(hours=26):
        signals["backup:stale"] = ("backup", "Yedek güncel değil; doğrulanmış yedek alın", "/settings/#backup")
    health = get_rate_health(max_age_days=2)
    if health["is_stale"]:
        signals["rate:stale"] = ("rate", "Döviz kuru güncel değil", "/settings/#exchange-settings")
    from sqlalchemy import extract

    with_orders = (
        db.session.execute(
            db.select(WorkOrder.party_id)
            .join(Party, WorkOrder.party_id == Party.id)
            .where(
                extract("year", WorkOrder.work_date) == today.year,
                extract("month", WorkOrder.work_date) == today.month,
                Party.is_active.is_(True),
            )
            .distinct()
        )
        .scalars()
        .all()
    )
    with_makbuz = (
        db.session.execute(db.select(Makbuz.party_id).where(Makbuz.year == today.year, Makbuz.month == today.month))
        .scalars()
        .all()
    )
    missing = len(set(with_orders) - set(with_makbuz))
    if missing > 0:
        signals["makbuz:missing"] = (
            "makbuz",
            f"{missing} doktorun hesap özeti henüz hazırlanmadı",
            f"/makbuzlar/kapanis?year={today.year}&month={today.month}",
        )
    existing = {n.source_key: n for n in db.session.scalars(db.select(Notification))}
    for key, (kind, title, target) in signals.items():
        if key not in existing:
            db.session.add(Notification(source_key=key, kind=kind, title=title, target_url=target))
        else:
            row = existing[key]
            if not row.is_active:
                for read in db.session.scalars(
                    db.select(NotificationRead).where(NotificationRead.notification_id == row.id)
                ):
                    db.session.delete(read)
                # Yeniden açılan uyarı listede yeni olay olarak üstte görünür.
                row.created_at = datetime.now()
            row.is_active = True
            row.title = title
            row.target_url = target
    for key, row in existing.items():
        if key not in signals:
            row.is_active = False
    checked = db.session.scalar(db.select(Settings).where(Settings.key == "notifications_last_checked_at"))
    if checked is None:
        checked = Settings(key="notifications_last_checked_at")
        db.session.add(checked)
    checked.value = datetime.now().isoformat(timespec="seconds")
    db.session.commit()


def last_checked_at() -> datetime | None:
    """Only a completed check may claim that the operational alerts are current."""
    from app.services.settings_service import get_setting

    try:
        return datetime.fromisoformat(get_setting("notifications_last_checked_at"))
    except ValueError:
        return None


def notification_overview(user_id: int, preview_limit: int = 6) -> tuple[int, list[dict]]:
    """Sağ üstteki zil için tek sorguda okunmamış sayısı ve kısa önizleme."""
    read_ids = set(
        db.session.scalars(db.select(NotificationRead.notification_id).where(NotificationRead.user_id == user_id))
    )
    rows = list(
        db.session.scalars(
            db.select(Notification)
            .where(Notification.is_active.is_(True))
            .order_by(Notification.created_at.desc(), Notification.id.desc())
        )
    )
    preview = [
        {
            "id": row.id,
            "kind": row.kind,
            "title": row.title,
            "target_url": row.target_url,
            "created_at": row.created_at,
            "is_read": row.id in read_ids,
        }
        for row in rows[:preview_limit]
    ]
    return sum(1 for row in rows if row.id not in read_ids), preview


def unread_count(user_id: int) -> int:
    read = db.select(NotificationRead.notification_id).where(NotificationRead.user_id == user_id)
    return (
        db.session.scalar(
            db.select(db.func.count(Notification.id)).where(
                Notification.is_active.is_(True), Notification.id.not_in(read)
            )
        )
        or 0
    )
