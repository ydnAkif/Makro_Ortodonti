from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.authz import permissions_required
from app.extensions import db
from app.models.models import Notification, NotificationRead
from app.services.notification_service import refresh_notifications

notifications_bp = Blueprint("notifications", __name__)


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
    target = request.referrer or url_for("notifications.index")
    return redirect(target)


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
    return redirect(url_for("notifications.index"))
