from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def liveness():
    """Liveness: el proceso responde. No toca dependencias externas."""
    return jsonify({"status": "ok"}), 200


@health_bp.get("/ping")
def ping():
    return jsonify({"message": "pong"}), 200
