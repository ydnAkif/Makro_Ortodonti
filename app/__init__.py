import json
import logging
import os
import time
from typing import Any, cast

from flask import Flask, request, url_for

from .config import Config, is_insecure_secret
from .extensions import db, login_manager, csrf, migrate
from . import user_loader  # noqa: F401 - registers user_loader


__version__ = "8.1.0"


logger = logging.getLogger(__name__)

# ── Request-scoped cache for settings that rarely change ──────────────
_settings_cache: dict[str, tuple[float, str]] = {}
_SETTINGS_CACHE_TTL = 300  # 5 minutes


def _get_cached_setting(key: str, default: str = "") -> str:
    """Return a Settings value with a short in-process TTL cache."""
    now = time.monotonic()
    cached = _settings_cache.get(key)
    if cached and (now - cached[0]) < _SETTINGS_CACHE_TTL:
        return cached[1]
    try:
        from .models.models import Settings

        row = db.session.execute(db.select(Settings.value).where(Settings.key == key)).scalar_one_or_none()
        value = row if row else default
    except Exception:
        logger.debug("Settings '%s' okunamadı", key, exc_info=True)
        value = default
    _settings_cache[key] = (now, value)
    return value


def invalidate_settings_cache(key: str | None = None) -> None:
    """Clear the settings cache. If *key* is given, only that entry."""
    if key:
        _settings_cache.pop(key, None)
    else:
        _settings_cache.clear()


def _page_url(page: int) -> str:
    """Build a URL for the current endpoint with a different page number."""
    args: dict[str, Any] = dict(request.args.to_dict(flat=True))
    args.pop("partial", None)
    args["page"] = page
    return url_for(cast(str, request.endpoint), **(request.view_args or {}), **args)


def _sort_url(key: str) -> str:
    args: dict[str, Any] = request.args.to_dict(flat=True)
    args.pop("partial", None)
    args.pop("page", None)
    args["sirala"] = "-" + key if request.args.get("sirala") == key else key
    return url_for(cast(str, request.endpoint), **(request.view_args or {}), **args)


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    if not app.testing and not app.debug:
        invalid_keys = [key for key in ("SECRET_KEY", "ENCRYPTION_KEY") if is_insecure_secret(app.config.get(key))]
        if invalid_keys:
            names = ", ".join(invalid_keys)
            raise RuntimeError(
                f"{names} eksik, kısa veya güvenli olmayan varsayılan değeri kullanıyor. "
                "Production başlamadan önce her anahtar için ayrı, kalıcı ve güçlü "
                "bir değer tanımlayın."
            )

    if app.config.get("TRUST_PROXY"):
        from werkzeug.middleware.proxy_fix import ProxyFix

        # Flask documents wrapping wsgi_app this way; mypy flags it as method-assign.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    from sqlalchemy.engine import make_url

    database_url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    if database_url.drivername.startswith("sqlite") and database_url.database not in (None, "", ":memory:"):
        os.makedirs(os.path.dirname(os.path.abspath(database_url.database)), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)

    def _fromjson(s):
        if not s:
            return []
        try:
            return json.loads(s)
        except (json.JSONDecodeError, TypeError):
            return []

    app.jinja_env.filters["fromjson"] = _fromjson

    from .authz import has_permission

    app.jinja_env.globals["has_permission"] = has_permission
    from .services.settings_service import get_int_setting

    app.jinja_env.globals["setting_days"] = get_int_setting

    from .services.work_order_items import line_items

    app.jinja_env.globals["line_items"] = line_items

    def _tip_lines(lines) -> str:
        """İpucu metni: her kalem bir satırda, tutarıyla."""
        return "\n".join(f"{line.name} · {_tl(line.amount)}" for line in lines)

    app.jinja_env.filters["tip_lines"] = _tip_lines

    def _pct_change(current, previous):
        """Önceki değere göre yüzde değişim; önceki değer yoksa None (rozet gösterilmez)."""
        try:
            current, previous = float(current or 0), float(previous or 0)
        except (TypeError, ValueError):
            return None
        if previous <= 0:
            return None
        return round((current - previous) * 100 / previous)

    app.jinja_env.globals["pct_change"] = _pct_change

    from .services.vat_service import work_order_vat

    app.jinja_env.globals["wo_vat"] = work_order_vat

    from .services.validation_service import normalize_optional_text

    app.jinja_env.filters["clean_optional"] = normalize_optional_text

    def _currency_symbol(currency):
        return {"TL": "₺", "EUR": "€", "USD": "$"}.get(currency, "₺")

    app.jinja_env.filters["currency_symbol"] = _currency_symbol

    from .services.formatting import format_number, format_tl

    def _tl(value, decimals: int = 2) -> str:
        return format_tl(value, decimals)

    app.jinja_env.filters["tl"] = _tl
    app.jinja_env.filters["num2"] = format_number
    app.jinja_env.filters["num"] = format_number

    from .services.validation_service import format_tr_phone, format_whatsapp_url

    app.jinja_env.filters["phone_display"] = format_tr_phone
    app.jinja_env.filters["whatsapp_url"] = format_whatsapp_url

    # Register transactional audit listeners before handling requests.
    from .services import audit_service  # noqa: F401

    # Registers the Turkish-aware tr_fold() function on SQLite connections.
    from .services import search_service  # noqa: F401
    from .services.observability import init_observability

    init_observability(app)

    # Auto-fetch exchange rates once per calendar day (non-blocking background).
    # ensure_daily_rate() itself no-ops on every call after the first one for
    # the current day (see its own _last_auto_check_date guard), so this must
    # run on every request rather than being gated again here — a per-process
    # "only once, ever" guard would mean the rate never refreshes past day 1
    # on a long-lived gunicorn worker.
    @app.before_request
    def _auto_fetch_rates():
        try:
            from .services.exchange_service import ensure_daily_rate

            ensure_daily_rate(max_age_days=2)
        except Exception:
            logger.debug("Auto-fetch exchange rates failed", exc_info=True)

    from .routes.auth import auth_bp
    from .routes.dashboard import dashboard_bp
    from .routes.parties import parties_bp
    from .routes.work_orders import work_orders_bp
    from .routes.party_imports import party_imports_bp
    from .routes.ledger import ledger_bp
    from .routes.treatments import treatments_bp
    from .routes.makbuzlar import makbuzlar_bp
    from .routes.payments import payments_bp
    from .routes.settings import settings_bp
    from .routes.whatsapp import whatsapp_bp
    from .routes.reports import reports_bp
    from .routes.health import health_bp
    from .routes.privacy import privacy_bp
    from .routes.api import api_bp
    from .routes.portal import portal_bp
    from .routes.notifications import notifications_bp
    from .routes.einvoices import einvoices_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(parties_bp, url_prefix="/parties")
    app.register_blueprint(work_orders_bp, url_prefix="/parties")
    app.register_blueprint(party_imports_bp, url_prefix="/parties")
    app.register_blueprint(ledger_bp, url_prefix="/parties")
    app.register_blueprint(treatments_bp, url_prefix="/treatments")
    app.register_blueprint(makbuzlar_bp, url_prefix="/makbuzlar")
    app.register_blueprint(payments_bp, url_prefix="/payments")
    app.register_blueprint(settings_bp, url_prefix="/settings")
    app.register_blueprint(whatsapp_bp, url_prefix="/whatsapp")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(health_bp)
    app.register_blueprint(privacy_bp, url_prefix="/privacy")
    app.register_blueprint(api_bp)
    app.register_blueprint(portal_bp, url_prefix="/portal")
    app.register_blueprint(notifications_bp, url_prefix="/notifications")
    app.register_blueprint(einvoices_bp, url_prefix="/einvoices")

    _rate_health_cache: dict[str, Any] = {"ts": 0.0, "val": None}

    @app.context_processor
    def inject_globals():
        from .services.exchange_service import get_rate_health

        clinic_name = _get_cached_setting("clinic_name", "Makro Ortodonti")
        portal_enabled = _get_cached_setting("portal_enabled", "false") == "true"
        notification_sound = _get_cached_setting("notification_sound", "true") != "false"

        now_mono = time.monotonic()
        if not app.testing and _rate_health_cache["val"] is not None and (now_mono - _rate_health_cache["ts"]) < 60:
            rate_health = _rate_health_cache["val"]
        else:
            try:
                rate_health = get_rate_health(max_age_days=2)
                _rate_health_cache["ts"] = now_mono
                _rate_health_cache["val"] = rate_health
            except Exception:
                logger.debug("Kur sağlık bilgisi okunamadı", exc_info=True)
                rate_health = None

        try:
            from .services.whatsapp_service import WhatsAppService

            whatsapp_state = WhatsAppService.quick_state()
        except Exception:
            whatsapp_state = "disconnected"

        # Varlık sürümü dosya değişme zamanını içerir: CSS/JS her değişince tarayıcı yenisini indirir.
        try:
            static_dir = os.path.join(app.root_path, "static")
            stamp = max(int(os.path.getmtime(os.path.join(static_dir, name))) for name in ("css/v6.css", "js/app.js"))
        except OSError:
            stamp = 0

        from flask_login import current_user
        from .services.notification_service import last_checked_at, notification_overview
        from .services.audit_service import get_recent_audit_logs

        if current_user.is_authenticated and has_permission(current_user, "clinical.view"):
            notification_count, notification_preview = notification_overview(current_user.id)
            recent_audit_logs = get_recent_audit_logs(limit=10)
        else:
            notification_count, notification_preview = 0, []
            recent_audit_logs = []

        return {
            "notification_count": notification_count,
            "notification_preview": notification_preview,
            "notifications_checked_at": last_checked_at() if current_user.is_authenticated else None,
            "recent_audit_logs": recent_audit_logs,
            "recent_actions": recent_audit_logs,
            "app_version": f"v{__version__}",
            "asset_version": f"{__version__}.{stamp}",
            "clinic_name": clinic_name,
            "portal_enabled": portal_enabled,
            "notification_sound": notification_sound,
            "rate_health": rate_health,
            "page_url": _page_url,
            "sort_url": _sort_url,
            "whatsapp_state": whatsapp_state,
            "party_type_labels": {
                "dentist": "Diş Hekimleri",
                "": "Diş Hekimleri",
            },
        }

    @app.cli.command("refresh-exchange-rate")
    def refresh_exchange_rate_command():
        """Scheduler-safe daily exchange-rate job."""
        from .services.exchange_service import fetch_and_store_rate

        rate = fetch_and_store_rate()
        print(f"EUR/TRY rate stored: {rate}")

    @app.cli.command("purge-expired-audit-logs")
    def purge_expired_audit_logs_command():
        """Delete audit rows older than the configured retention period."""
        from datetime import datetime, timedelta, timezone
        from .models.models import AuditLog

        days = int(app.config.get("AUDIT_RETENTION_DAYS", 3650))
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
        result = db.session.execute(db.delete(AuditLog).where(AuditLog.occurred_at < cutoff))
        db.session.commit()
        print(f"Purged {result.rowcount or 0} audit rows older than {days} days")

    @app.cli.command("purge-old-login-logs")
    def purge_old_login_logs_command():
        """Delete login attempt rows older than 7 days."""
        from datetime import datetime, timedelta, timezone
        from .models.models import LoginAttempt

        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        result = db.session.execute(db.delete(LoginAttempt).where(LoginAttempt.created_at < cutoff))
        db.session.commit()
        print(f"Purged {result.rowcount or 0} login attempt rows older than 7 days")

    from .services.usage_service import init_usage_tracking

    init_usage_tracking(app)

    from .services.scheduler_service import init_scheduler

    init_scheduler(app)

    from .cli import register_cli_commands

    register_cli_commands(app)

    # Auto-reconnect WhatsApp in the background if a paired session exists.
    from .services.whatsapp_service import WhatsAppService

    WhatsAppService.init_app(app)

    from .services.makbuz_send_queue import MakbuzSendQueue

    MakbuzSendQueue.init_app(app)

    from .services.bulk_message_queue import BulkMessageQueue

    BulkMessageQueue.init_app(app)

    return app
