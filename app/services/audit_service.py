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

from app.models.models import AuditLog, Party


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

        # Keep the business description even when the source is later deleted.
        context = {}
        for key in ("party_id", "patient_name", "apparatus_type", "year", "month", "receipt_no", "name", "username"):
            value = getattr(obj, key, None)
            if value is not None:
                context[key] = _json_value(value)
        party_id = context.get("party_id")
        if party_id and obj.__class__.__name__ in {"WorkOrder", "Makbuz", "Receipt", "PartyPayment"}:
            party = session.get(Party, party_id)
            if party:
                context["party_name"] = party.display_name
        if context:
            changes["_context"] = {"old": [], "new": [context]}

        identity = state.identity
        row = AuditLog(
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
        rows.append(row)
        if action == "create" and not identity:
            session.info.setdefault("audit_pending_identities", []).append((row, obj))

    if rows:
        session.info["audit_in_progress"] = True
        try:
            session.add_all(rows)
        finally:
            session.info.pop("audit_in_progress", None)


@event.listens_for(Session, "after_flush_postexec")
def fill_audit_identities(session: Session, _flush_context) -> None:
    for row, obj in session.info.pop("audit_pending_identities", []):
        identity = inspect(obj).identity
        if identity:
            row.entity_id = str(identity[0])


@event.listens_for(Session, "after_soft_rollback")
def clear_audit_identities(session: Session, _previous_transaction) -> None:
    session.info.pop("audit_pending_identities", None)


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
    field = changes.get(key)
    if not isinstance(field, dict):
        return None
    value = field.get("new")
    return value[0] if isinstance(value, list) and value else (value if not isinstance(value, list) else None)


def _item_description(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    raw = raw.strip()
    if raw.startswith(("[", "{")):
        try:
            items = json.loads(raw)
        except ValueError:
            return "İşlem bilgisi okunamadı"
        if not isinstance(items, list):
            return "İşlem bilgisi okunamadı"
        names = [
            item["name"].strip()
            for item in items
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()
        ]
        return ", ".join(names[:2]) + (f" +{len(names) - 2} işlem" if len(names) > 2 else "") if names else None
    return raw[:160] + ("…" if len(raw) > 160 else "")


def format_audit_log(
    log: AuditLog, settings_map: dict[int, str] | None = None, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    changes: dict[str, dict[str, list[Any]]] = {}
    if log.changes_json:
        try:
            parsed = json.loads(log.changes_json)
            if isinstance(parsed, dict):
                changes = {key: value for key, value in parsed.items() if isinstance(value, dict)}
        except Exception:
            changes = {}

    context = dict(context or {})
    saved_context = _changed_value(changes, "_context")
    if isinstance(saved_context, dict):
        context.update(saved_context)

    def value(key):
        changed = _changed_value(changes, key)
        if changed is not None:
            return changed
        previous = changes.get(key, {}).get("old")
        return context.get(key) or (previous[0] if isinstance(previous, list) and previous else None)

    def describe(title, *details):
        text = " · ".join(str(part) for part in details if part)
        return f"{title}: {text}" if text else title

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
        target_url = (
            f"/payments/receipts/{log.entity_id}"
            if entity_type == "Receipt" and log.entity_id and action != "delete"
            else "/payments/"
        )
        if action == "delete":
            title = describe("Tahsilat silindi", value("receipt_no"), value("party_name"))
        elif action == "update":
            label = "Tahsilat iptal edildi" if _changed_value(changes, "voided_at") else "Tahsilat güncellendi"
            title = describe(label, value("receipt_no"), value("party_name"))
        else:
            amount_val = value("amount")
            title = describe(
                "Tahsilat alındı",
                value("party_name"),
                f"{_format_currency_try(amount_val)} ₺" if amount_val is not None else value("receipt_no"),
            )

    elif entity_type == "WorkOrder":
        entity_label = "İş Emri"
        icon = "bi-clipboard2-check"
        target_url = "/parties/work-orders"
        if value("party_id") and log.entity_id and action != "delete":
            target_url = f"/parties/{value('party_id')}/work-orders/{log.entity_id}/edit"
        label = {"delete": "İş emri silindi", "update": "İş emri güncellendi"}.get(action, "Yeni iş emri")
        title = describe(label, value("party_name"), value("patient_name"), _item_description(value("apparatus_type")))

    elif entity_type == "Party":
        entity_label = "Doktor"
        icon = "bi-person-vcard"
        target_url = f"/parties/{log.entity_id}" if log.entity_id and action != "delete" else "/parties/"
        if action == "delete":
            label = "Doktor kaydı silindi"
        elif action == "update":
            active = _changed_value(changes, "is_active")
            label = (
                ("Doktor aktifleştirildi" if str(active).lower() in ("true", "1") else "Doktor pasife alındı")
                if active is not None
                else "Doktor bilgileri güncellendi"
            )
        else:
            label = "Yeni doktor eklendi"
        title = describe(label, value("name"))

    elif entity_type == "Makbuz":
        entity_label = "Hesap Özeti"
        icon = "bi-file-text"
        pid, year, month = value("party_id"), value("year"), value("month")
        target_url = f"/makbuzlar/{pid}" if pid and action != "delete" else "/makbuzlar/"
        if pid and year and month and action != "delete":
            target_url += f"?year={int(year)}&month={int(month)}"
        label = "Hesap özeti " + ACTION_LABELS.get(action, "güncellendi")
        period = f"{int(month):02d}/{int(year)}" if year and month else None
        title = describe(label, value("party_name"), period)

    elif entity_type == "User":
        entity_label = "Kullanıcı"
        icon = "bi-person"
        target_url = "/settings/#users"
        uname = value("username")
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
        tname = value("name")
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
        title = f"e-Fatura hazırlığı oluşturuldu: {inv_no}" if inv_no else "e-Fatura hazırlığı güncellendi"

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
    """Business activity feed; the complete technical trail stays in privacy/audit."""
    try:
        from app.extensions import db
        from app.models.models import Makbuz, Receipt, Settings, WorkOrder

        rows = list(
            db.session.scalars(
                db.select(AuditLog)
                .where(AuditLog.entity_type.in_(ENTITY_LABELS))
                .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
                .limit(max(100, limit * 10))
            )
        )
        if not rows:
            return []

        setting_ids = {
            int(r.entity_id) for r in rows if r.entity_type == "Settings" and r.entity_id and r.entity_id.isdigit()
        }
        settings_map = dict(
            db.session.execute(db.select(Settings.id, Settings.key).where(Settings.id.in_(setting_ids))).all()
        )
        contexts: dict[tuple[str, str], dict] = {}
        party_ids = set()
        for model in (WorkOrder, Makbuz, Receipt, Party):
            ids = {
                int(r.entity_id)
                for r in rows
                if r.entity_type == model.__name__ and r.entity_id and r.entity_id.isdigit() and r.action != "delete"
            }
            if not ids:
                continue
            fields = [
                key
                for key in ("party_id", "patient_name", "apparatus_type", "year", "month", "receipt_no", "name")
                if hasattr(model, key)
            ]
            query = db.select(model.id, *(getattr(model, key) for key in fields)).where(model.id.in_(ids))
            for source in db.session.execute(query).mappings():
                context = {key: source[key] for key in fields}
                contexts[(model.__name__, str(source["id"]))] = context
                if context.get("party_id"):
                    party_ids.add(context["party_id"])
        parties = dict(db.session.execute(db.select(Party.id, Party.name).where(Party.id.in_(party_ids))).all())
        for context in contexts.values():
            if context.get("party_id") in parties:
                context["party_name"] = parties[context["party_id"]]

        request_entities: dict[str, set[str]] = {}
        for row in rows:
            if row.request_id:
                request_entities.setdefault(row.request_id, set()).add(row.entity_type)
        created = {
            (r.request_id, r.entity_type, r.entity_id)
            for r in rows
            if r.request_id and r.entity_id and r.action == "create"
        }
        shown = set()
        formatted = []
        for row in rows:
            try:
                identity = (row.request_id, row.entity_type, row.entity_id)
                if row.request_id and row.entity_id:
                    if identity in shown or (row.action == "update" and identity in created):
                        continue
                entities = request_entities.get(row.request_id, set())
                # One collection has one receipt and several allocations. An order
                # edit also recalculates a summary. Show the user's primary action.
                if row.entity_type in {"PartyPayment", "MakbuzPayment", "Makbuz"} and "Receipt" in entities:
                    continue
                if row.entity_type == "Makbuz" and "WorkOrder" in entities:
                    continue
                if row.entity_type == "Settings":
                    changes = json.loads(row.changes_json or "{}")
                    if not isinstance(changes, dict):
                        continue
                    key = _changed_value(changes, "key")
                    if not key and row.entity_id and row.entity_id.isdigit():
                        key = settings_map.get(int(row.entity_id))
                    if key not in SETTING_LABELS:
                        continue
                formatted.append(
                    format_audit_log(
                        row, settings_map=settings_map, context=contexts.get((row.entity_type, row.entity_id))
                    )
                )
                if row.request_id and row.entity_id:
                    shown.add(identity)
                if len(formatted) >= limit:
                    break
            except (TypeError, ValueError, KeyError, IndexError):
                logging.getLogger(__name__).exception("Denetim kaydı biçimlendirilemedi: %s", row.id)
        return formatted
    except Exception:
        logging.getLogger(__name__).exception("Denetim kayıtları okunamadı")
        return []
