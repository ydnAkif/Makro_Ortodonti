from flask import Blueprint, render_template, redirect, url_for, flash, request, send_file
from flask_login import login_required, current_user
from datetime import date

from app.extensions import db
from app.models.models import Settings, ExchangeRate, User
from app.authz import permissions_required
from app.services.einvoice_service import AUTO_MODES, auto_mode
from app.services.settings_service import NUMBER_SETTINGS, get_setting

settings_bp = Blueprint("settings", __name__)


@settings_bp.route("/")
@login_required
@permissions_required("settings.manage")
def index():
    settings = db.session.execute(db.select(Settings)).scalars().all()
    settings_dict = {s.key: s.value for s in settings}

    exchange_rates = (
        db.session.execute(db.select(ExchangeRate).order_by(ExchangeRate.rate_date.desc()).limit(30)).scalars().all()
    )

    smtp_password_configured = bool(settings_dict.get("smtp_password"))

    from app.services.backup_service import list_backups

    backups = list_backups()
    users = db.session.execute(db.select(User).order_by(User.id.asc())).scalars().all()

    return render_template(
        "settings/index.html",
        settings=settings_dict,
        smtp_password_configured=smtp_password_configured,
        exchange_rates=exchange_rates,
        today=date.today(),
        backups=backups,
        users=users,
        einvoice_modes=AUTO_MODES,
        einvoice_mode=auto_mode(),
        system=_system_info(),
    )


def _system_info() -> dict:
    """Ayarlar > Sistem: sürüm, veritabanı yeri/boyutu ve kayıt sayıları (salt okunur)."""
    from pathlib import Path

    from sqlalchemy import inspect, text

    from app.models.models import Party, Receipt, WorkOrder
    from app.services.backup_service import _backup_dir, _db_path

    path = _db_path()
    size = path.stat().st_size if path and path.exists() else 0
    with db.engine.connect() as connection:
        schema = (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if inspect(connection).has_table("alembic_version")
            else None
        )
    heads = sorted(
        p.stem.split("_")[0] + "_" + p.stem.split("_")[1]
        for p in (Path(__file__).resolve().parents[2] / "migrations" / "versions").glob("2026*.py")
    )
    count = lambda model: db.session.scalar(db.select(db.func.count()).select_from(model)) or 0  # noqa: E731
    return {
        "schema": schema,
        "schema_behind": bool(schema and heads and schema < heads[-1]),
        "db_path": str(path) if path else "—",
        "db_size": f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{size // 1024} KB",
        "backup_dir": str(_backup_dir()),
        "counts": {"parties": count(Party), "work_orders": count(WorkOrder), "receipts": count(Receipt)},
    }


@settings_bp.route("/update", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def update_settings():
    allowed_keys = {
        "clinic_name",
        "clinic_address",
        "clinic_phone",
        "clinic_email",
        "tax_id",
        "clinic_tax_office",
        "invoice_prefix",
        "invoice_footer_text",
        "smtp_server",
        "smtp_port",
        "smtp_username",
        "smtp_password",
        "whatsapp_auto_send_makbuz",
        "portal_enabled",
        "backup_mirror_dir",
        "einvoice_auto_mode",
        "whatsapp_payment_reminders",
        "reminder_after_days",
        "reminder_cooldown_days",
        "overdue_alert_days",
        "monthly_collection_target",
        "notification_sound",
        "usage_tracking",
    }

    submitted_keys = [key for key in request.form.keys() if key in allowed_keys]
    if not submitted_keys:
        flash("Güncellenecek ayar bulunamadı.", "warning")
        return redirect(url_for("settings.index"))

    for key in submitted_keys:
        value = request.form.get(key, "").strip()

        if key == "backup_mirror_dir" and value:
            from pathlib import Path

            mirror = Path(value).expanduser()
            if not mirror.is_absolute() or not mirror.is_dir():
                flash("İkinci yedek klasörü bulunamadı. Mevcut bir klasörün tam yolunu girin.", "danger")
                return redirect(url_for("settings.index"))
            value = str(mirror)

        if key == "einvoice_auto_mode" and value not in AUTO_MODES:
            continue
        if key in ("whatsapp_payment_reminders", "notification_sound", "usage_tracking") and value not in (
            "true",
            "false",
        ):
            continue
        if key in NUMBER_SETTINGS:
            _default, low, high = NUMBER_SETTINGS[key]
            if not value.isdigit() or not low <= int(value) <= high:
                flash(f"Gün değeri {low}–{high} arasında olmalı; bu alan değiştirilmedi.", "warning")
                continue
        if key == "monthly_collection_target" and value:
            from app.services.validation_service import parse_decimal

            target = parse_decimal(value)
            if target is None or target < 0:
                flash("Geçerli bir aylık hedef girin; hedef değiştirilmedi.", "warning")
                continue
            value = str(target) if target else ""

        if key == "smtp_password":
            if not value:
                continue
            if value.startswith("gAAAAA"):
                pass
            else:
                from app.services.security_service import encrypt_value

                value = encrypt_value(value)

        setting = db.session.execute(db.select(Settings).where(Settings.key == key)).scalar_one_or_none()
        if setting:
            setting.value = value
        else:
            db.session.add(Settings(key=key, value=value))

    db.session.commit()

    # Önbelleklenen ayarlar değişti — cache'i temizle
    from app import invalidate_settings_cache

    for key in submitted_keys:
        invalidate_settings_cache(key)
    from app.services.usage_service import reset_enabled_cache

    reset_enabled_cache()

    flash("Ayarlar güncellendi.", "success")
    return redirect(url_for("settings.index"))


@settings_bp.post("/email/test")
@login_required
@permissions_required("settings.manage")
def send_test_email():
    from app.services.email_service import send_test_email as deliver

    success, message = deliver(request.form.get("test_email_to", ""))
    flash(message, "success" if success else "danger")
    return redirect(url_for("settings.index") + "#email-settings")


@settings_bp.route("/exchange-rate/add", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def add_exchange_rate():
    rate_date_str = request.form.get("rate_date", "")
    eur_try_rate_str = request.form.get("eur_try_rate", "")
    usd_try_rate_str = request.form.get("usd_try_rate", "")

    if not rate_date_str or not eur_try_rate_str:
        flash("Tarih ve EUR/TRY kur değeri zorunludur.", "danger")
        return redirect(url_for("settings.index"))

    from app.services.validation_service import parse_date, parse_decimal

    rate_date = parse_date(rate_date_str)
    eur_try_rate = parse_decimal(eur_try_rate_str, "0.0001")
    usd_try_rate = parse_decimal(usd_try_rate_str, "0.0001") if usd_try_rate_str else None

    if not rate_date or eur_try_rate is None or eur_try_rate <= 0:
        flash("Geçersiz tarih veya kur değeri girildi.", "danger")
        return redirect(url_for("settings.index"))

    existing = db.session.execute(
        db.select(ExchangeRate).where(ExchangeRate.rate_date == rate_date, ExchangeRate.source == "ecb")
    ).scalar_one_or_none()

    if existing:
        existing.eur_to_try = eur_try_rate
        if usd_try_rate is not None and usd_try_rate > 0:
            existing.usd_to_try = usd_try_rate
    else:
        db.session.add(
            ExchangeRate(
                rate_date=rate_date,
                eur_to_try=eur_try_rate,
                usd_to_try=usd_try_rate,
                source="ecb",
            )
        )

    db.session.commit()
    flash(f"{rate_date} tarihli kur eklendi/güncellendi.", "success")
    return redirect(url_for("settings.index"))


@settings_bp.route("/backup/create", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def create_backup():
    from app.services.backup_service import create_backup as _create_backup

    try:
        dest = _create_backup()
        flash(f"Yedek alındı: {dest.name}", "success")
    except Exception as exc:
        flash(f"Yedekleme başarısız: {exc}", "danger")
    return redirect(url_for("settings.index") + "#backup")


@settings_bp.route("/backup/download/<filename>")
@login_required
@permissions_required("settings.manage")
def download_backup(filename):
    from app.services.backup_service import get_backup_path

    path = get_backup_path(filename)
    if not path:
        flash("Yedek dosyası bulunamadı.", "danger")
        return redirect(url_for("settings.index") + "#backup")
    return send_file(path, as_attachment=True, download_name=filename)


@settings_bp.route("/exchange-rate/fetch", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def fetch_exchange_rate():
    from app.services.exchange_service import fetch_and_store_rate

    try:
        rate = fetch_and_store_rate()
        flash(f"Güncel kur: 1 EUR = {rate:.4f} TRY", "success")
    except Exception as e:
        flash(f"Kur çekilirken hata oluştu: {str(e)}", "danger")
    return redirect(url_for("settings.index"))


@settings_bp.route("/backup/restore/<filename>", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def restore_backup_route(filename):
    from app.services.backup_service import get_backup_path

    path = get_backup_path(filename)
    if not path:
        flash("Yedek dosyası bulunamadı.", "danger")
        return redirect(url_for("settings.index") + "#backup")
    return _restore(path)


def _restore(path):
    from app.services.backup_service import restore_with_safety

    try:
        safety, upgraded = restore_with_safety(path)
    except Exception as exc:
        flash(f"Yedek geri yüklenemedi; mevcut veritabanı değiştirilmedi: {exc}", "danger")
        return redirect(url_for("settings.index") + "#backup")
    message = (
        f"Yedek geri yüklendi. Geri yüklemeden önceki hâl {safety.name} adıyla yedeklendi; "
        "yanlış dosyaysa listeden onu geri yükleyin."
    )
    if upgraded:
        message += " Yedek eski sürümdendi; veritabanı yapısı güncellendi."
    flash(message, "success")
    return redirect(url_for("settings.index") + "#backup")


@settings_bp.post("/backup/upload-restore")
@login_required
@permissions_required("settings.manage")
def upload_restore():
    """Bilgisayardan seçilen .db yedeğini (ikinci klasör, eski bilgisayar…) geri yükler."""
    from app.services.backup_service import save_uploaded_backup

    upload = request.files.get("backup_file")
    if not upload or not upload.filename:
        flash("Geri yüklemek için bir yedek dosyası seçin.", "warning")
        return redirect(url_for("settings.index") + "#backup")
    if not upload.filename.lower().endswith(".db"):
        flash("Yalnız .db uzantılı yedek dosyaları geri yüklenebilir.", "danger")
        return redirect(url_for("settings.index") + "#backup")
    try:
        saved = save_uploaded_backup(upload)
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("settings.index") + "#backup")
    return _restore(saved)


@settings_bp.get("/klasorler")
@login_required
@permissions_required("settings.manage")
def browse_folders():
    from flask import jsonify

    from app.services.backup_service import browse_directories

    return jsonify(browse_directories(request.args.get("yol")))


@settings_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    import bcrypt

    current_pw = request.form.get("current_password", "")
    new_pw = request.form.get("new_password", "")
    confirm_pw = request.form.get("confirm_password", "")

    if not current_pw or not new_pw:
        flash("Mevcut şifre ve yeni şifre alanları zorunludur.", "danger")
        return redirect(url_for("settings.index") + "#users")

    if not bcrypt.checkpw(current_pw.encode("utf-8"), current_user.password_hash.encode("utf-8")):
        flash("Mevcut şifreniz hatalı.", "danger")
        return redirect(url_for("settings.index") + "#users")

    if len(new_pw) < 8:
        flash("Yeni şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("settings.index") + "#users")

    if new_pw != confirm_pw:
        flash("Yeni şifre ve tekrarı eşleşmiyor.", "danger")
        return redirect(url_for("settings.index") + "#users")

    current_user.password_hash = bcrypt.hashpw(new_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    db.session.commit()
    flash("Şifreniz başarıyla güncellendi.", "success")
    return redirect(url_for("settings.index") + "#users")


@settings_bp.route("/users/add", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def add_user():
    import bcrypt

    username = request.form.get("username", "").strip()
    full_name = request.form.get("full_name", "").strip() or username
    role = request.form.get("role", "staff").strip().lower()
    password = request.form.get("password", "")

    if not username or not password:
        flash("Kullanıcı adı ve şifre zorunludur.", "danger")
        return redirect(url_for("settings.index") + "#users")

    if role not in ("admin", "staff"):
        role = "staff"

    if len(password) < 8:
        flash("Şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("settings.index") + "#users")

    existing = db.session.execute(db.select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        flash(f"'{username}' kullanıcı adı zaten kayıtlı.", "danger")
        return redirect(url_for("settings.index") + "#users")

    pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    user = User(
        username=username,
        full_name=full_name,
        password_hash=pw_hash,
        role=role,
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    flash(f"'{username}' ({role}) kullanıcısı oluşturuldu.", "success")
    return redirect(url_for("settings.index") + "#users")


@settings_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def toggle_user_active(user_id: int):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("Kendi hesabınızı pasife alamazsınız.", "warning")
        return redirect(url_for("settings.index") + "#users")

    user.is_active = not user.is_active
    db.session.commit()
    durum = "aktifleştirildi" if user.is_active else "pasife alındı"
    flash(f"'{user.username}' hesabı {durum}.", "success")
    return redirect(url_for("settings.index") + "#users")


@settings_bp.route("/kullanim")
@login_required
@permissions_required("settings.manage")
def usage():
    """Hangi ekranların ve eylemlerin ne kadar kullanıldığı; az kullanılanlar üstte."""
    from app.services.usage_service import table_ready, usage_report

    if not table_ready():
        return render_template(
            "settings/usage.html", needs_upgrade=True, rows=[], period="90", area="", areas=[], unused=0
        )
    period = request.args.get("donem", "90")
    days = {"30": 30, "90": 90, "tumu": None}.get(period, 90)
    rows = usage_report(days)
    area = request.args.get("alan", "")
    if area:
        rows = [row for row in rows if row["area"] == area]
    return render_template(
        "settings/usage.html",
        rows=rows,
        period=period,
        area=area,
        areas=sorted({row["area"] for row in usage_report(days)}),
        unused=sum(1 for row in rows if not row["count"]),
        tracking_on=get_setting("usage_tracking", "true") != "false",
    )


@settings_bp.post("/kullanim/olay")
@login_required
def usage_event():
    """app.js'ten gelen arayüz olayı (⌘K, kısayol, tema...); yalnız izinli adlar sayılır."""
    from app.services.usage_service import UI_EVENTS, record

    name = (request.get_json(silent=True) or {}).get("event", "")
    if name not in UI_EVENTS:
        return "", 400
    record(name, "UI")
    return "", 204


@settings_bp.post("/sifirla")
@login_required
@permissions_required("settings.manage")
def reset_database():
    """Deneme verilerini temizler; önce doğrulanmış yedek alır, yedek alınamazsa hiçbir şey silmez."""
    from app.services.reset_service import CONFIRM_PHRASE, phrase_ok, reset_operational_data

    if not phrase_ok(request.form.get("confirm_phrase", "")):
        flash(f'Onaylamak için "{CONFIRM_PHRASE}" yazın. Hiçbir veri silinmedi.', "warning")
        return redirect(url_for("settings.index") + "#reset")
    try:
        backup, counts = reset_operational_data(
            delete_doctors=request.form.get("delete_doctors") == "on",
            reset_opening=request.form.get("reset_opening") == "on",
            actor=current_user,
        )
    except Exception as exc:
        db.session.rollback()
        flash(f"Yedek alınamadığı için sıfırlama yapılmadı: {exc}", "danger")
        return redirect(url_for("settings.index") + "#reset")
    summary = ", ".join(f"{label}: {count}" for label, count in counts.items() if count)
    flash(
        f"Veritabanı sıfırlandı. Önce yedek alındı ({backup.name}); geri dönmek için Yedekleme bölümünü kullanın. "
        f"Silinenler — {summary or 'kayıt yoktu'}.",
        "success",
    )
    return redirect(url_for("settings.index") + "#backup")
