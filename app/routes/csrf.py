from flask import Blueprint, jsonify

from libs.auth import CSRF_HEADER, get_csrf_token

csrf_bp = Blueprint("csrf", __name__)


@csrf_bp.get("/csrf-token")
def csrf_token():
    """Token CSRF de la sesión. Enviarlo en el header X-CSRF-Token en POST/PUT/PATCH/DELETE a /api/."""
    return jsonify({"csrf_token": get_csrf_token(), "header": CSRF_HEADER}), 200
