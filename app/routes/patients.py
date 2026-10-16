"""Legacy /patients routes — kept as redirects for bookmark compatibility."""

from flask import Blueprint, redirect, url_for
from flask_login import login_required

patients_bp = Blueprint("patients", __name__)


@patients_bp.route("/", defaults={"path": ""})
@patients_bp.route("/<path:path>")
@login_required
def catch_all(path):
    """Eski hasta adreslerini hekim listesine yönlendirir."""
    return redirect(url_for("parties.list_parties"))
