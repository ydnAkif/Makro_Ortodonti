from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from flask import g, has_request_context, request
from flask_login import current_user
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.models.models import AuditLog


REDACTED_FIELDS = {"password_hash", "api_token_hash", "smtp_password", "luca_password", "qr_code", "session_data"}


def _json_value(value):
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    if hasattr(value, "value"):
        return value.value
    return value if isinstance(value, (str, int, float, bool, type(None))) else repr(value)


@event.listens_for(Session, "before_flush")
def create_audit_rows(session: Session, _flush_context, _instances) -> None:
    """Capture ORM mutations in the same transaction as the business change."""
    if session.info.get("audit_in_progress"):
        return

    rows = []
    candidates = [("create", obj) for obj in session.new]
    candidates += [("update", obj) for obj in session.dirty if session.is_modified(obj, include_collections=False)]
    candidates += [("delete", obj) for obj in session.deleted]
    for action, obj in candidates:
        if isinstance(obj, AuditLog):
            continue
        state = inspect(obj)
        changes: dict[str, dict[str, Any]] = {}
        is_secret_setting = (
            getattr(obj, "__tablename__", "") == "settings" and getattr(obj, "key", "") in REDACTED_FIELDS
        )
        for attr in state.mapper.column_attrs:
            key = attr.key
            history = state.attrs[key].history
            if action == "update" and not history.has_changes():
                continue
            if key in REDACTED_FIELDS or (is_secret_setting and key == "value"):
                changes[key] = {"old": "[REDACTED]", "new": "[REDACTED]"}
            else:
                changes[key] = {
                    "old": [_json_value(v) for v in history.deleted],
                    "new": [_json_value(v) for v in history.added],
                }

        if getattr(obj, "__tablename__", "") == "settings" and hasattr(obj, "key"):
            if "key" not in changes:
                changes["key"] = {"old": [obj.key], "new": [obj.key]}

        identity = state.identity
        rows.append(
            AuditLog(
                actor_user_id=int(current_user.id) if has_request_context() and current_user.is_authenticated else None,
                actor_username=current_user.username
                if has_request_context() and current_user.is_authenticated
                else "system",
                action=action,
                entity_type=obj.__class__.__name__,
                entity_id=str(identity[0]) if identity else None,
                request_id=getattr(g, "request_id", None) if has_request_context() else None,
                ip_address=request.remote_addr if has_request_context() else None,
                endpoint=request.endpoint if has_request_context() else None,
                changes_json=json.dumps(changes, ensure_ascii=False, sort_keys=True),
            )
        )

    if rows:
        session.info["audit_in_progress"] = True
        try:
            session.add_all(rows)
        finally:
            session.info.pop("audit_in_progress", None)


ENTITY_LABELS = {
    "Party": "Doktor",
    "WorkOrder": "İş Emri",
    "PartyPayment": "Tahsilat",
    "MakbuzPayment": "Tahsilat",
    "Receipt": "Tahsilat Makbuzu",
    "Makbuz": "Hesap Özeti",
    "Settings": "Ayar",
    "User": "Kullanıcı",
    "Treatment": "Katalog",
    "ExchangeRate": "Döviz Kuru",
    "WhatsAppSession": "WhatsApp",
    "EInvoiceDocument": "E-Fatura",
}

SETTING_LABELS = {
    "whatsapp_auto_send_makbuz": "WhatsApp otomatik gönderim",
    "whatsapp_payment_reminders": "WhatsApp ödeme hatırlatıcı",
    "whatsapp_session_id": "WhatsApp oturumu",
    "whatsapp_phone_number": "WhatsApp telefon numarası",
    "clinic_name": "Klinik adı",
    "clinic_address": "Klinik adresi",
    "clinic_phone": "Klinik telefonu",
    "clinic_email": "Klinik e-postası",
    "tax_id": "Vergi no / TCKN",
    "invoice_prefix": "Fatura ön eki",
    "invoice_next_number": "Fatura sıra no",
    "invoice_footer_text": "Fatura alt metni",
    "default_exchange_rate_source": "Döviz kuru kaynağı",
    "portal_enabled": "Doktor portalı",
    "currency_symbol_eur": "EUR sembolü",
    "currency_symbol_try": "TRY sembolü",
}

ACTION_LABELS = {
    "create": "oluşturuldu",
    "update": "güncellendi",
    "delete": "silindi",
}


def _format_currency_try(val: Any) -> str:
    try:
        num = float(val)
        return f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(val)


def _changed_value(changes: dict, key: str):
    value = changes.get(key, {}).get("new")
    return value[0] if isinstance(value, list) and value else (value if not isinstance(value, list) else None)


def format_audit_log(log: AuditLog, settings_map: dict[int, str] | None = None) -> dict[str, Any]:
    changes: dict[str, dict[str, list[Any]]] = {}
    if log.changes_json:
        try:
            parsed = json.loads(log.changes_json)
            if isinstance(parsed, dict):
                changes = {key: value for key, value in parsed.items() if isinstance(value, dict)}
        except Exception:
            changes = {}

    entity_type = log.entity_type or ""
    action = log.action or ""
    actor = log.actor_username or "Sistem"
    entity_label = ENTITY_LABELS.get(entity_type, entity_type or "İşlem")
    icon = "bi-clock-history"
    target_url: str | None = None

    if entity_type == "Settings":
        entity_label = "Ayar"
        icon = "bi-gear"
        target_url = "/settings/"
        key = None
        if "key" in changes and changes["key"].get("new"):
            key = changes["key"]["new"][0]
        elif settings_map and log.entity_id and str(log.entity_id).isdigit():
            key = settings_map.get(int(log.entity_id))

        if key == "whatsapp_auto_send_makbuz":
            val = _changed_value(changes, "value")
            if str(val).lower() in ("true", "1", "on"):
                title = "WhatsApp otomatik gönderim açıldı"
            elif str(val).lower() in ("false", "0", "off"):
                title = "WhatsApp otomatik gönderim kapatıldı"
            else:
                title = "WhatsApp otomatik gönderim ayarı güncellendi"
        elif key == "whatsapp_payment_reminders":
            val = _changed_value(changes, "value")
            if str(val).lower() in ("true", "1", "on"):
                title = "WhatsApp ödeme hatırlatıcı açıldı"
            elif str(val).lower() in ("false", "0", "off"):
                title = "WhatsApp ödeme hatırlatıcı kapatıldı"
            else:
                title = "WhatsApp ödeme hatırlatıcı güncellendi"
        elif key in SETTING_LABELS:
            title = f"Ayar güncellendi: {SETTING_LABELS[key]}"
        elif key:
            title = f"Ayar güncellendi: {key}"
        else:
            title = "Sistem ayarları güncellendi"

    elif entity_type in ("PartyPayment", "MakbuzPayment", "Receipt"):
        entity_label = "Tahsilat"
        icon = "bi-wallet2"
        target_url = "/payments/"
        if action == "delete":
            title = f"Tahsilat silindi (#{log.entity_id})" if log.entity_id else "Tahsilat silindi"
        elif action == "update":
            title = f"Tahsilat güncellendi (#{log.entity_id})" if log.entity_id else "Tahsilat güncellendi"
        else:
            amount_val = _changed_value(changes, "amount")
            if amount_val is not None:
                title = f"Tahsilat alındı: {_format_currency_try(amount_val)} ₺"
            else:
                title = f"Tahsilat alındı (#{log.entity_id})" if log.entity_id else "Tahsilat kaydedildi"

    elif entity_type == "WorkOrder":
        entity_label = "İş Emri"
        icon = "bi-clipboard2-check"
        target_url = "/parties/work-orders"
        app_type = _changed_value(changes, "apparatus_type")
        if action == "delete":
            title = f"İş emri silindi (#{log.entity_id})" if log.entity_id else "İş emri silindi"
        elif action == "update":
            title = f"İş emri güncellendi (#{log.entity_id})" if log.entity_id else "İş emri güncellendi"
        else:
            if app_type and log.entity_id:
                title = f"Yeni iş emri: {app_type} (#{log.entity_id})"
            elif app_type:
                title = f"Yeni iş emri: {app_type}"
            elif log.entity_id:
                title = f"Yeni iş emri (#{log.entity_id})"
            else:
                title = "Yeni iş emri oluşturuldu"

    elif entity_type == "Party":
        entity_label = "Doktor"
        icon = "bi-person-vcard"
        target_url = f"/parties/{log.entity_id}" if log.entity_id and action != "delete" else "/parties/"
        if action == "delete":
            title = f"Doktor kaydı silindi (#{log.entity_id})" if log.entity_id else "Doktor kaydı silindi"
        elif action == "update":
            if "is_active" in changes and changes["is_active"].get("new"):
                is_act = changes["is_active"]["new"][0]
                title = "Doktor aktifleştirildi" if str(is_act).lower() in ("true", "1") else "Doktor pasife alındı"
            else:
                title = (
                    f"Doktor bilgileri güncellendi (#{log.entity_id})"
                    if log.entity_id
                    else "Doktor bilgileri güncellendi"
                )
        else:
            title = f"Yeni doktor eklendi (#{log.entity_id})" if log.entity_id else "Yeni doktor eklendi"

    elif entity_type == "Makbuz":
        entity_label = "Hesap Özeti"
        icon = "bi-file-text"
        pid = _changed_value(changes, "party_id")
        target_url = f"/makbuzlar/{pid}" if pid and action != "delete" else "/makbuzlar/"
        if action == "delete":
            title = f"Hesap özeti silindi (#{log.entity_id})" if log.entity_id else "Hesap özeti silindi"
        elif action == "update":
            title = f"Hesap özeti güncellendi (#{log.entity_id})" if log.entity_id else "Hesap özeti güncellendi"
        else:
            title = f"Hesap özeti oluşturuldu (#{log.entity_id})" if log.entity_id else "Hesap özeti oluşturuldu"

    elif entity_type == "User":
        entity_label = "Kullanıcı"
        icon = "bi-person"
        target_url = "/settings/#users"
        uname = _changed_value(changes, "username")
        if action == "delete":
            title = (
                f"Kullanıcı silindi: {uname}"
                if uname
                else (f"Kullanıcı silindi (#{log.entity_id})" if log.entity_id else "Kullanıcı silindi")
            )
        elif action == "update":
            title = (
                f"Kullanıcı güncellendi: {uname}"
                if uname
                else (f"Kullanıcı güncellendi (#{log.entity_id})" if log.entity_id else "Kullanıcı güncellendi")
            )
        else:
            title = (
                f"Yeni kullanıcı: {uname}"
                if uname
                else (f"Yeni kullanıcı eklendi (#{log.entity_id})" if log.entity_id else "Yeni kullanıcı eklendi")
            )

    elif entity_type == "Treatment":
        entity_label = "Katalog"
        icon = "bi-journal-text"
        target_url = "/treatments/"
        tname = _changed_value(changes, "name")
        if action == "delete":
            title = f"İşlem silindi: {tname}" if tname else "İşlem silindi"
        elif action == "update":
            title = f"İşlem güncellendi: {tname}" if tname else "İşlem güncellendi"
        else:
            title = f"Yeni işlem: {tname}" if tname else "Yeni işlem eklendi"

    elif entity_type == "ExchangeRate":
        entity_label = "Döviz Kuru"
        icon = "bi-currency-exchange"
        target_url = "/settings/#exchange-settings"
        rate = _changed_value(changes, "eur_to_try") or _changed_value(changes, "eur_try_rate")
        title = f"Döviz kuru kaydedildi: {rate} ₺" if rate else "Döviz kuru güncellendi"

    elif entity_type == "WhatsAppSession":
        entity_label = "WhatsApp"
        icon = "bi-whatsapp"
        target_url = "/whatsapp/"
        title = "WhatsApp oturumu güncellendi"

    elif entity_type == "EInvoiceDocument":
        entity_label = "E-Fatura"
        icon = "bi-receipt"
        target_url = "/einvoices/"
        inv_no = _changed_value(changes, "invoice_no")
        title = f"E-Fatura hazırlandı: {inv_no}" if inv_no else "E-Fatura hazırlandı"

    else:
        action_tr = ACTION_LABELS.get(action, action)
        title = f"{entity_label} {action_tr}"

    time_display = log.occurred_at.strftime("%d.%m.%Y %H:%M") if log.occurred_at else ""

    return {
        "id": log.id,
        "occurred_at": log.occurred_at,
        "time_display": time_display,
        "actor": actor,
        "action": action,
        "entity_type": entity_type,
        "entity_id": log.entity_id,
        "entity_label": entity_label,
        "icon": icon,
        "title": title,
        "target_url": target_url,
    }


def get_recent_audit_logs(limit: int = 10) -> list[dict[str, Any]]:
    """Son eylemleri (AuditLog) kullanıcı dostu başlık ve detaylarla çeker."""
    try:
        from app.extensions import db
        from app.models.models import Settings

        rows = list(
            db.session.scalars(
                db.select(AuditLog).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(limit)
            )
        )
        if not rows:
            return []

        setting_ids = [
            int(r.entity_id) for r in rows if r.entity_type == "Settings" and r.entity_id and str(r.entity_id).isdigit()
        ]
        settings_map: dict[int, str] = {}
        if setting_ids:
            try:
                settings_rows = db.session.scalars(db.select(Settings).where(Settings.id.in_(setting_ids)))
                settings_map = {s.id: s.key for s in settings_rows}
            except Exception:
                settings_map = {}

        formatted = []
        for row in rows:
            try:
                formatted.append(format_audit_log(row, settings_map=settings_map))
            except (TypeError, ValueError, KeyError, IndexError):
                logging.getLogger(__name__).exception("Denetim kaydı biçimlendirilemedi: %s", row.id)
        return formatted
    except Exception:
        logging.getLogger(__name__).exception("Denetim kayıtları okunamadı")
        return []
