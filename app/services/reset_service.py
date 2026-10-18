"""Canlı kullanıma geçmeden önce deneme verilerini temizleme. Her zaman önce doğrulanmış yedek alınır."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.extensions import db
from app.models.models import (
    AuditLog,
    DispatchRun,
    EInvoiceDocument,
    EInvoiceSequence,
    Makbuz,
    MakbuzPayment,
    MakbuzSendLog,
    Notification,
    NotificationRead,
    Party,
    PartyPayment,
    Receipt,
    ReceiptSequence,
    User,
    WorkOrder,
)

CONFIRM_PHRASE = "SIFIRLA"


def _rows(statement: Any) -> int:
    result: Any = db.session.execute(statement)
    return int(result.rowcount or 0)


def phrase_ok(value: str) -> bool:
    # "sıfırla", "sifirla", "SIFIRLA" hepsi kabul; Türkçe İ/ı büyütme farkı onayı bozmasın.
    return (value or "").strip().replace("İ", "I").replace("i", "ı").upper() == CONFIRM_PHRASE


def reset_operational_data(*, delete_doctors: bool, reset_opening: bool, actor: User | None) -> tuple[Path, dict]:
    """İş emri, hesap özeti, tahsilat/fiş, gönderim, fatura taslağı ve bildirimleri siler.

    Kalanlar: kullanıcılar, ayarlar, işlem kataloğu, döviz kurları, WhatsApp oturumu,
    denetim kaydı ve (istenmedikçe) doktorlar. Yedek alınamazsa hiçbir şey silinmez.
    """
    from app.services.backup_service import create_backup

    backup = create_backup()
    counts: dict[str, int] = {}
    for label, model in (
        ("Tahsilat parçası", MakbuzPayment),
        ("Açılış borcu ödemesi", PartyPayment),
        ("Tahsilat fişi", Receipt),
        ("Fiş sayacı", ReceiptSequence),
        ("Gönderim kaydı", MakbuzSendLog),
        ("Gönderim işi", DispatchRun),
        ("Fatura taslağı", EInvoiceDocument),
        ("Fatura sayacı", EInvoiceSequence),
        ("Hesap özeti", Makbuz),
        ("İş emri", WorkOrder),
        ("Bildirim okuma", NotificationRead),
        ("Bildirim", Notification),
    ):
        counts[label] = _rows(db.delete(model))
    if reset_opening:
        counts["Açılış borcu sıfırlanan doktor"] = _rows(
            db.update(Party).where(Party.previous_balance != 0).values(previous_balance=0)
        )
    if delete_doctors:
        # Portal kullanıcısına bağlı doktorlar kullanıcıyla birlikte korunur.
        linked = db.select(User.party_id).where(User.party_id.is_not(None))
        counts["Doktor"] = _rows(db.delete(Party).where(Party.id.not_in(linked)))
    db.session.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            actor_username=actor.username if actor else None,
            action="delete",
            entity_type="DatabaseReset",
            changes_json=json.dumps({"backup": backup.name, "counts": counts}, ensure_ascii=False),
        )
    )
    db.session.commit()
    return backup, counts
