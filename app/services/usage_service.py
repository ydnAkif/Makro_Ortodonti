"""Özellik kullanım sayacı: hangi ekran ve eylemin ne sıklıkla kullanıldığını sayar.

Her başarılı istek (ve app.js'ten gelen arayüz olayları) bellekteki sayaca
eklenir, en geç dakikada bir tek işlemde `feature_usage` tablosuna yazılır.
Kişisel veri tutulmaz: yalnız uç nokta adı, yöntem, gün ve sayı.
"""

from __future__ import annotations

import atexit
import logging
import threading
import time
from collections import Counter
from datetime import date

from sqlalchemy.dialects.sqlite import insert

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 60
SKIPPED_ENDPOINTS = {"static", "health.health", "settings.usage_event"}

# app.js'ten kabul edilen arayüz olayları; başka ad sayılmaz.
UI_EVENTS = {
    "ui:palette": "Arama paleti (⌘K) açıldı",
    "ui:shortcut": "Klavye kısayolu kullanıldı",
    "ui:shortcuts-help": "Kısayol yardımı açıldı",
    "ui:theme": "Tema değiştirildi",
    "ui:columns": "Tablo sütunu gizlendi/gösterildi",
    "ui:notifications": "Bildirim paneli açıldı",
}

AREA_LABELS = {
    "dashboard": "Genel bakış",
    "parties": "Doktorlar",
    "work_orders": "İş emirleri",
    "party_imports": "Aktarımlar",
    "ledger": "Cari ekstre",
    "makbuzlar": "Hesap özetleri / ay kapanışı",
    "payments": "Tahsilat",
    "notifications": "Bildirimler",
    "einvoices": "Faturalanacaklar",
    "whatsapp": "WhatsApp",
    "reports": "Raporlar",
    "treatments": "Katalog",
    "settings": "Ayarlar",
    "privacy": "KVKK / denetim",
    "portal": "Doktor portalı",
    "auth": "Giriş",
    "api": "İç API",
    "api_v1": "İç API",
    "health": "Sistem durumu",
    "ui": "Arayüz",
}

_lock = threading.Lock()
_pending: Counter[tuple[str, str, date]] = Counter()
_last_flush = time.monotonic()


_enabled_cache: dict[str, float | bool] = {"at": 0.0, "value": True}


def tracking_enabled() -> bool:
    """Ayarlar > Sistem > Kullanım sayacı (varsayılan açık); her istekte veritabanına gitmemek için 30 sn önbellek."""
    if time.monotonic() - float(_enabled_cache["at"]) > 30:
        try:
            from app.services.settings_service import get_setting

            _enabled_cache["value"] = get_setting("usage_tracking", "true") != "false"
        except Exception:
            _enabled_cache["value"] = True
        _enabled_cache["at"] = time.monotonic()
    return bool(_enabled_cache["value"])


def reset_enabled_cache() -> None:
    _enabled_cache["at"] = 0.0


def record(endpoint: str | None, method: str = "GET") -> None:
    if not endpoint or endpoint in SKIPPED_ENDPOINTS or not tracking_enabled():
        return
    with _lock:
        _pending[(endpoint, method, date.today())] += 1


def maybe_flush(app, force: bool = False) -> None:
    """Bekleyen sayıları yazar; istek oturumundan bağımsız ayrı bağlantı kullanır."""
    global _last_flush
    with _lock:
        if not _pending or (not force and time.monotonic() - _last_flush < FLUSH_SECONDS):
            return
        batch = dict(_pending)
        _pending.clear()
        _last_flush = time.monotonic()
    from app.extensions import db
    from app.models.models import FeatureUsage

    try:
        with app.app_context(), db.engine.begin() as connection:
            for (endpoint, method, day), count in batch.items():
                statement = insert(FeatureUsage).values(endpoint=endpoint, method=method, day=day, count=count)
                connection.execute(
                    statement.on_conflict_do_update(
                        index_elements=["endpoint", "method", "day"],
                        set_={"count": FeatureUsage.count + count},
                    )
                )
    except Exception:
        # Sayaç uygulamayı asla durdurmaz; yazılamayan sayılar bir sonraki denemeye kalır.
        logger.warning("Kullanım sayacı yazılamadı", exc_info=True)
        with _lock:
            _pending.update(batch)


def init_usage_tracking(app) -> None:
    from flask import request
    from flask_login import current_user

    @app.after_request
    def _count_request(response):
        if response.status_code < 400 and current_user.is_authenticated and request.method in ("GET", "POST"):
            record(request.endpoint, request.method)
            maybe_flush(app)
        return response

    atexit.register(maybe_flush, app, True)


def table_ready() -> bool:
    """Sayaç tablosu yoksa (migration çalışmamış) sayfa hata yerine yönlendirme gösterir."""
    from sqlalchemy import inspect

    from app.extensions import db

    return inspect(db.engine).has_table("feature_usage")


def usage_report(days: int | None = None) -> list[dict]:
    """Bütün kayıtlı ekran/eylemleri sayılarıyla döndürür; hiç kullanılmayanlar dahil."""
    from flask import current_app

    from app.extensions import db
    from app.models.models import FeatureUsage

    maybe_flush(current_app._get_current_object(), force=True)  # type: ignore[attr-defined]
    query = db.select(
        FeatureUsage.endpoint,
        FeatureUsage.method,
        db.func.sum(FeatureUsage.count),
        db.func.max(FeatureUsage.day),
    ).group_by(FeatureUsage.endpoint, FeatureUsage.method)
    if days:
        from datetime import timedelta

        query = query.where(FeatureUsage.day >= date.today() - timedelta(days=days))
    counts = {
        (endpoint, method): (int(total or 0), last) for endpoint, method, total, last in db.session.execute(query)
    }

    rows: dict[tuple[str, str], dict] = {}
    for rule in current_app.url_map.iter_rules():
        if rule.endpoint in SKIPPED_ENDPOINTS:
            continue
        for method in sorted((rule.methods or set()) & {"GET", "POST"}):
            rows.setdefault((rule.endpoint, method), {"rule": rule.rule})
    for name in UI_EVENTS:
        rows.setdefault((name, "UI"), {"rule": UI_EVENTS[name]})
    for key in counts:
        rows.setdefault(key, {"rule": ""})

    report = []
    for (endpoint, method), info in rows.items():
        total, last = counts.get((endpoint, method), (0, None))
        area = endpoint.split(":" if endpoint.startswith("ui:") else ".")[0]
        report.append(
            {
                "endpoint": endpoint,
                "method": method,
                "rule": info["rule"],
                "area": AREA_LABELS.get(area, area),
                "count": total,
                "last_used": last,
            }
        )
    report.sort(key=lambda row: (row["count"], row["area"], row["endpoint"]))
    return report
