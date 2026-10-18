import logging
from zipfile import BadZipFile

from flask import Blueprint, render_template, redirect, url_for, flash, request, Response
from flask_login import login_required

from app.extensions import db
from app.services.http_utils import content_disposition
from app.models.models import Party, PartyType
from app.authz import permissions_required
from app.services.search_service import tr_equals
from app.services.validation_service import normalize_display_name, neutralize_formula_prefix

logger = logging.getLogger(__name__)
party_imports_bp = Blueprint("party_imports", __name__)


@party_imports_bp.route("/import", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def import_parties():
    """Diş hekimlerini Excel dosyasından toplu içe aktar (A: Ad, B: Telefon, C: E-posta, D: Adres, E: Vergi/TC No, F: Not)."""
    if request.method == "POST":
        file = request.files.get("file")
        if not file:
            flash("Dosya seçilmedi.", "danger")
            return redirect(url_for("party_imports.import_parties"))

        filename = (file.filename or "").lower()
        if not (filename.endswith(".xlsx") or filename.endswith(".xls")):
            flash("Yalnızca .xlsx veya .xls dosyaları desteklenir.", "danger")
            return redirect(url_for("party_imports.import_parties"))

        try:
            import io
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(file.read()), read_only=True, data_only=True)
            ws = wb.active
            added, updated, skipped = 0, 0, 0

            def _text(value, limit):
                return str(value).strip()[:limit] if value is not None and str(value).strip() else None

            for row in ws.iter_rows(min_row=2, values_only=True):
                name = _text(row[0] if row else None, 200)
                if not name:
                    skipped += 1
                    continue
                name = normalize_display_name(neutralize_formula_prefix(name))
                phone = _text(row[1] if len(row) > 1 else None, 20)
                email = _text(row[2] if len(row) > 2 else None, 200)
                address = neutralize_formula_prefix(_text(row[3] if len(row) > 3 else None, 2000))
                tax_id = _text(row[4] if len(row) > 4 else None, 50)
                notes = neutralize_formula_prefix(_text(row[5] if len(row) > 5 else None, 2000))

                # Yalnızca isimle eşleştir (Türkçe duyarlı): aynı telefonu paylaşan
                # farklı isimli kayıtlar (ör. iki şubeli klinik) ayrı satır kalmalı.
                existing = (
                    db.session.execute(
                        db.select(Party).where(
                            Party.party_type == PartyType.DENTIST,
                            tr_equals(Party.name, name),
                        )
                    )
                    .scalars()
                    .first()
                )

                if existing:
                    existing.name = name
                    existing.phone = phone or existing.phone
                    existing.email = email or existing.email
                    existing.address = address or existing.address
                    existing.tax_id = tax_id or existing.tax_id
                    existing.notes = notes or existing.notes
                    existing.is_active = True
                    updated += 1
                else:
                    db.session.add(
                        Party(
                            party_type=PartyType.DENTIST,
                            name=name,
                            phone=phone,
                            email=email,
                            address=address,
                            tax_id=tax_id,
                            notes=notes,
                            is_active=True,
                        )
                    )
                    added += 1

            db.session.commit()
            wb.close()
            flash(f"İçe aktarma tamamlandı: {added} yeni, {updated} güncellendi, {skipped} atlandı.", "success")
            return redirect(url_for("parties.list_parties"))
        except (KeyError, IndexError, ValueError, OSError, BadZipFile) as exc:
            db.session.rollback()
            logger.warning("Hekim içe aktarma: dosya okunamadı: %s", exc)
            flash(
                "Dosya okunamadı. Geçerli bir .xlsx dosyası olduğundan ve beklenen sütun düzenine "
                "sahip olduğundan emin olun.",
                "danger",
            )
            return redirect(url_for("party_imports.import_parties"))
        except Exception:
            db.session.rollback()
            logger.exception("Hekim içe aktarma sırasında beklenmeyen hata")
            flash("İçe aktarma sırasında beklenmeyen bir hata oluştu.", "danger")
            return redirect(url_for("party_imports.import_parties"))

    return render_template("parties/import.html")


def _migration_upload_path(token: str):
    import os
    import tempfile

    if not token or not all(ch in "0123456789abcdef" for ch in token) or len(token) != 32:
        return None
    return os.path.join(tempfile.gettempdir(), f"makro_gecis_{token}.xlsx")


@party_imports_bp.route("/gecis-aktarimi", methods=["GET", "POST"])
@login_required
@permissions_required("settings.manage")
def migration_import():
    """Go-live: sahibin Excel'inden iş emirleri ve devreden borçlar (önizleme → onay)."""
    import os
    import secrets

    from flask import session

    from app.services.migration_import_service import apply_plan, build_plan

    if request.method == "GET":
        return render_template("parties/migration_import.html", plan=None)

    action = request.form.get("action", "preview")
    create_missing = request.form.get("create_missing") == "on"
    if action == "preview":
        file = request.files.get("file")
        if not file or not (file.filename or "").lower().endswith(".xlsx"):
            flash("Bir .xlsx dosyası seçin.", "danger")
            return redirect(url_for("party_imports.migration_import"))
        content = file.read()
        try:
            plan = build_plan(content, create_missing_doctors=create_missing)
        except (KeyError, ValueError, OSError, BadZipFile) as exc:
            logger.warning("Geçiş aktarımı: dosya okunamadı: %s", exc)
            flash("Dosya okunamadı. Geçerli bir .xlsx dosyası seçin.", "danger")
            return redirect(url_for("party_imports.migration_import"))
        token = secrets.token_hex(16)
        path = _migration_upload_path(token) or ""
        with open(path, "wb") as handle:
            handle.write(content)
        session["migration_token"] = token
        return render_template(
            "parties/migration_import.html",
            plan=plan,
            token=token,
            create_missing=create_missing,
            filename=file.filename,
        )

    token = request.form.get("token", "")
    path = _migration_upload_path(token)
    if path is None or token != session.get("migration_token") or not os.path.exists(path):
        flash("Önizleme süresi doldu; dosyayı yeniden yükleyin.", "danger")
        return redirect(url_for("party_imports.migration_import"))
    try:
        with open(path, "rb") as handle:
            plan = build_plan(handle.read(), create_missing_doctors=create_missing)
        result = apply_plan(plan)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("party_imports.migration_import"))
    finally:
        session.pop("migration_token", None)
        try:
            os.remove(path)
        except OSError:
            pass
    flash(
        f"Aktarım tamamlandı: {result['work_orders']} iş emri, {result['openings']} devreden borç, "
        f"{result['doctors']} yeni doktor. {result['periods']} aylık özet güncellendi.",
        "success",
    )
    return redirect(url_for("parties.list_parties"))


@party_imports_bp.route("/gecis-aktarimi/sablon.xlsx")
@login_required
@permissions_required("settings.manage")
def migration_template():
    from app.services.migration_import_service import template_workbook

    return Response(
        template_workbook(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": content_disposition("gecis_aktarimi_sablonu.xlsx", download=True)},
    )


@party_imports_bp.route("/bilgi-aktarimi", methods=["GET", "POST"])
@login_required
@permissions_required("settings.manage")
def doctor_info_import():
    import os
    import secrets
    import time
    from flask import session
    from app.services.doctor_info_import_service import build_info_plan, apply_info_plan

    if request.method == "GET":
        return render_template("parties/info_import.html", plan=None)
    token = session.get("info_import_token", "")
    path = _migration_upload_path(token)
    if request.form.get("action") == "confirm":
        if (
            not path
            or token != request.form.get("token")
            or not os.path.exists(path)
            or time.time() - session.get("info_import_time", 0) > 3600
        ):
            flash("Önizleme süresi doldu; dosyayı yeniden yükleyin.", "danger")
            return redirect(url_for("party_imports.doctor_info_import"))
        try:
            with open(path, "rb") as handle:
                plan = build_info_plan(handle.read())
            count = apply_info_plan(plan, session.get("info_import_digest", ""))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("party_imports.doctor_info_import"))
        finally:
            os.remove(path)
            for key in ("info_import_token", "info_import_time", "info_import_digest"):
                session.pop(key, None)
        flash(f"{count} doktorun bilgileri güncellendi.", "success")
        return redirect(url_for("parties.list_parties"))
    file = request.files.get("file")
    if not file or not (file.filename or "").lower().endswith(".xlsx"):
        flash("Bir .xlsx dosyası seçin.", "danger")
        return redirect(url_for("party_imports.doctor_info_import"))
    content = file.read()
    try:
        plan = build_info_plan(content)
    except (KeyError, ValueError, OSError, BadZipFile):
        flash("Dosya okunamadı. Geçerli bir .xlsx dosyası seçin.", "danger")
        return redirect(url_for("party_imports.doctor_info_import"))
    if path and os.path.exists(path):
        os.remove(path)
    token = secrets.token_hex(16)
    path = _migration_upload_path(token)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
    session["info_import_token"] = token
    session["info_import_time"] = time.time()
    session["info_import_digest"] = plan["digest"]
    return render_template("parties/info_import.html", plan=plan, token=token)


@party_imports_bp.route("/bilgi-aktarimi/sablon.xlsx")
@login_required
@permissions_required("settings.manage")
def doctor_info_template():
    import io
    from openpyxl import Workbook
    from app.services.validation_service import neutralize_formula_prefix

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Doktor bilgileri"
    sheet.append(["Doktor ID", "Doktor", "E-posta", "TCKN/VKN", "Vergi dairesi", "Fatura ünvanı"])
    for doctor in db.session.scalars(db.select(Party).where(Party.party_type == PartyType.DENTIST).order_by(Party.id)):
        sheet.append(
            [
                doctor.id,
                neutralize_formula_prefix(doctor.name),
                *[
                    neutralize_formula_prefix(getattr(doctor, key) or "")
                    for key in ("email", "tax_id", "tax_office", "billing_title")
                ],
            ]
        )
    out = io.BytesIO()
    workbook.save(out)
    workbook.close()
    return Response(
        out.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": content_disposition("doktor_bilgileri.xlsx", download=True)},
    )
