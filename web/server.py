"""Fábrica de la aplicación Flask.

En producción se sirve con gunicorn desde la raíz del repo (lo lanza entrypoint.py):
    gunicorn --config gunicorn.conf.py web.server:flask_app
"""
import os
import re
import time
import uuid
from datetime import date, datetime

from flask import Flask, g, jsonify, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from core.logger import logger
from core.use_cases.errors import (
    AuthenticationError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TooManyRequestsError,
    UseCaseError,
    ValidationError,
)
from web.routes.api_models.requests import RequestValidationError
from web.routes.health import health_bp

USE_CASE_ERROR_STATUS = {
    ValidationError: 400,
    AuthenticationError: 401,
    ForbiddenError: 403,
    NotFoundError: 404,
    ConflictError: 409,
    TooManyRequestsError: 429,
}

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


class JSONProvider(DefaultJSONProvider):
    sort_keys = False
    ensure_ascii = False

    @staticmethod
    def default(o):
        # Flask serializa datetime en formato HTTP por defecto: usamos ISO 8601.
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def create_app():
    flask_app = Flask(__name__, static_folder=None)
    flask_app.json = JSONProvider(flask_app)

    # -----------------------------------------------------
    # Configuración
    # -----------------------------------------------------
    # Sin SECRET_KEY ni sesión: la app no usa cookies. Si agregás un auth que las
    # necesite (sesión de Flask para un frontend), definí SECRET_KEY aquí.
    flask_app.config.update(
        MAX_CONTENT_LENGTH=int(os.getenv("MAX_CONTENT_LENGTH", 1 * 1024 * 1024)),
    )

    # Detrás de un reverse proxy (nginx, traefik, LB): confiar en N saltos de X-Forwarded-*.
    proxy_hops = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))
    if proxy_hops > 0:
        flask_app.wsgi_app = ProxyFix(
            flask_app.wsgi_app, x_for=proxy_hops, x_proto=proxy_hops, x_host=proxy_hops
        )

    # -----------------------------------------------------
    # Ciclo de vida de la petición
    # -----------------------------------------------------
    @flask_app.before_request
    def before_request():
        request_id = request.headers.get("X-Request-ID", "")
        if not REQUEST_ID_PATTERN.fullmatch(request_id):
            request_id = uuid.uuid4().hex

        g.request_id = request_id
        g.request_started_at = time.perf_counter()
        # Todas las líneas de log de esta petición llevan el request id.
        logger.set_process_context(f"req:{request_id}")
        logger.set_context_key("")

    @flask_app.after_request
    def after_request(response):
        response.headers["X-Request-ID"] = g.get("request_id", "")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")

        if request.path not in ("/health", "/ping"):
            elapsed_ms = (time.perf_counter() - g.get("request_started_at", time.perf_counter())) * 1000
            logger.info(
                "%s %s %s %.1fms", request.method, request.path, response.status_code, elapsed_ms
            )
        return response

    # -----------------------------------------------------
    # Blueprints
    # -----------------------------------------------------
    flask_app.register_blueprint(health_bp)

    # -----------------------------------------------------
    # Manejo de errores (todas las respuestas de error en JSON)
    # -----------------------------------------------------
    @flask_app.errorhandler(UseCaseError)
    def use_case_error(error):
        status = next(
            (code for error_class, code in USE_CASE_ERROR_STATUS.items() if isinstance(error, error_class)),
            400,
        )
        return jsonify({"error": str(error)}), status

    @flask_app.errorhandler(RequestValidationError)
    def request_validation_error(error):
        return jsonify({"error": str(error)}), 400

    @flask_app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify({"error": error.description, "request_id": g.get("request_id")}), error.code

    @flask_app.errorhandler(Exception)
    def unhandled_error(error):
        logger.exception("Unhandled error")
        return jsonify({"error": "Error interno del servidor", "request_id": g.get("request_id")}), 500

    logger.info("Flask application initialized")
    return flask_app


flask_app = create_app()
