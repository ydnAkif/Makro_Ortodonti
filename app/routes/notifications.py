from urllib.parse import urlsplit

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.authz import permissions_required
from app.extensions import db
from app.models.models import Notification, NotificationRead
from app.services.notification_service import refresh_notifications, unread_count

notifications_bp = Blueprint("notifications", __name__)


def _return_url() -> str:
    """Keep panel actions on the originating local page."""
    target = request.referrer or ""
    fallback = url_for("notifications.index")
    try:
        parts = urlsplit(target)
    except ValueError:
        return fallback
    if parts.scheme and parts.scheme not in {"http", "https"}:
        return fallback
    if parts.netloc and parts.netloc != request.host:
        return fallback
    if not parts.path.startswith("/") or parts.path.startswith("//") or "\\" in parts.path:
        return fallback
    return parts.path + ("?" + parts.query if parts.query else "")


@notifications_bp.route("/")
@login_required
@permissions_required("clinical.view")
def index():
    tab = request.args.get("tab", "uyarilar").strip()
    read_ids = set(
        db.session.scalars(
            db.select(NotificationRead.notification_id).where(NotificationRead.user_id == current_user.id)
        )
    )
    query = db.select(Notification).where(Notification.is_active.is_(True))
    if request.args.get("durum") == "okunmadi":
        query = query.where(Notification.id.not_in(read_ids))
    notifications = list(
        db.session.scalars(query.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(100))
    )
    from app.services.audit_service import get_recent_audit_logs

    activity_logs = get_recent_audit_logs(limit=50) if tab == "hareketler" else []
    return render_template(
        "notifications/index.html",
        notifications=notifications,
        read_ids=read_ids,
        tab=tab,
        activity_logs=activity_logs,
    )


@notifications_bp.post("/refresh")
@login_required
@permissions_required("clinical.view")
def refresh():
    refresh_notifications()
    flash("Bildirimler güncellendi.", "success")
    return redirect(_return_url())


@notifications_bp.post("/<int:notification_id>/read")
@login_required
@permissions_required("clinical.view")
def mark_read(notification_id):
    db.get_or_404(Notification, notification_id)
    identity = (notification_id, current_user.id)
    read = db.session.get(NotificationRead, identity)
    if request.form.get("unread") == "1":
        if read:
            db.session.delete(read)
    elif not read:
        db.session.add(NotificationRead(notification_id=notification_id, user_id=current_user.id))
    db.session.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(
            id=notification_id, is_read=request.form.get("unread") != "1", count=unread_count(current_user.id)
        )
    return redirect(_return_url())
