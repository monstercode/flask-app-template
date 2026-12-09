# ==========================================================================
# EJEMPLO (desactivado): rutas /api/auth (login, logout, me).
# Ver la sección «Ejemplo incluido» del README para activarlo.
# Para usarlo, descomentá todo el archivo; si no lo necesitás, borralo.
# ==========================================================================
# from flask import Blueprint, g, jsonify
#
# from app_logger import logger
# from app_services import services
# from libs.auth import (
#     current_user_id,
#     end_user_session,
#     get_csrf_token,
#     login_required,
#     start_user_session,
# )
# from routes.api_models.auth import LoginRequest
#
# auth_bp = Blueprint("auth", __name__)
#
#
# @auth_bp.post("/login")
# def login():
#     data = LoginRequest.from_request()
#     user = services.get("use_cases.auth").login(data.username, data.password)
#     csrf_token = start_user_session(user["id"])
#     logger.info("User %s logged in", user["id"])
#     return jsonify({"user": user, "csrf_token": csrf_token}), 200
#
#
# @auth_bp.post("/logout")
# @login_required
# def logout():
#     logger.info("User %s logged out", g.user_id)
#     end_user_session()
#     return jsonify({"status": "ok", "csrf_token": get_csrf_token()}), 200
#
#
# @auth_bp.get("/me")
# def me():
#     """Usuario actual (o null) y el token CSRF de la sesión."""
#     user_id = current_user_id()
#     user = services.get("use_cases.auth").get_user(user_id) if user_id is not None else None
#     if user is None and user_id is not None:
#         end_user_session()
#     return jsonify({"user": user, "csrf_token": get_csrf_token()}), 200
