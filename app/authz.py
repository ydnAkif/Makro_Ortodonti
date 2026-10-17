from __future__ import annotations

from functools import wraps

from flask import flash, jsonify, redirect, url_for
from flask_login import current_user


ADMIN_PERMISSIONS = frozenset({"*"})
STAFF_PERMISSIONS = frozenset(
    {
        "clinical.view",
        "clinical.edit",
        "billing.view",
        "billing.edit",
        "reports.view",
        "messaging.use",
    }
)
# Deliberately admin-only, not part of STAFF_PERMISSIONS above: reversing a
# makbuz's paid status (billing.cancel_makbuz) and deleting an individual
# collection entry (payments.delete_payment) both destroy financial history
# that a receptionist/bookkeeper role shouldn't be able to erase alone —
# see TODO.md's v2.0 "staff role restrictions" item.

ROLE_PERMISSIONS = {
    "admin": ADMIN_PERMISSIONS,
    "staff": STAFF_PERMISSIONS,
}


def has_permission(user, permission: str) -> bool:
    role = getattr(user, "role", None)
    permissions = ROLE_PERMISSIONS.get(role, frozenset()) if role is not None else frozenset()
    return "*" in permissions or permission in permissions


def permissions_required(*permissions: str):
    """Require every named permission from the centralized role matrix."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if not all(has_permission(current_user, permission) for permission in permissions):
                flash("Bu işlem için yetkiniz bulunmuyor.", "danger")
                return redirect(url_for("dashboard.index"))
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def resolve_api_user():
    """Internal JSON requests use the same authenticated session as the UI."""
    return current_user if current_user.is_authenticated else None


def api_permissions_required(*permissions: str):
    """Like permissions_required, but for the JSON API: 401/403 JSON
    instead of an HTML redirect for the application's fetch requests."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = resolve_api_user()
            if user is None:
                return jsonify({"error": "unauthorized"}), 401
            if not all(has_permission(user, permission) for permission in permissions):
                return jsonify({"error": "forbidden"}), 403
            return view_func(*args, **kwargs)

        return wrapped

    return decorator
