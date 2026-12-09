"""Autenticación: hashing de contraseñas, sesión y CSRF.

- El id del usuario autenticado vive solo en la cookie de sesión firmada (HttpOnly).
- Las peticiones a /api/ que cambian estado deben enviar el token CSRF de la
  sesión en el header X-CSRF-Token (synchronizer token pattern). El cliente lo
  obtiene con GET /api/auth/me antes del login.
"""
import hmac
import os
import secrets
from functools import lru_cache, wraps

import bcrypt
from flask import g, jsonify, request, session

# bcrypt solo usa los primeros 72 bytes de la contraseña.
MAX_PASSWORD_BYTES = 72
# Factor de coste. Bajarlo solo en tests automatizados.
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))

CSRF_HEADER = "X-CSRF-Token"
CSRF_PROTECTED_PREFIX = "/api/"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


# ---------------------------------------------------------------- passwords

def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("ascii")


def verify_password(password, password_hash):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


@lru_cache(maxsize=1)
def dummy_hash():
    """Hash usado para gastar el mismo tiempo cuando el usuario no existe (evita user enumeration)."""
    return hash_password("dummy-password-for-timing")


# ------------------------------------------------------------------ session

def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def start_user_session(user_id):
    # Sesión nueva en el login: evita session fixation.
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    return get_csrf_token()


def end_user_session():
    session.clear()


def current_user_id():
    user_id = session.get("user_id")
    return user_id if isinstance(user_id, int) else None


# --------------------------------------------------------------------- CSRF

def csrf_is_valid():
    expected = session.get("csrf_token")
    received = request.headers.get(CSRF_HEADER, "")
    return bool(expected) and hmac.compare_digest(expected, received)


def check_csrf():
    """Hook before_request. Devuelve una respuesta 403 si el token no es válido."""
    if (
        request.method in UNSAFE_METHODS
        and request.path.startswith(CSRF_PROTECTED_PREFIX)
        and not csrf_is_valid()
    ):
        return jsonify({"error": "Token CSRF inválido o ausente."}), 403
    return None


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user_id = current_user_id()
        if user_id is None:
            return jsonify({"error": "Debes iniciar sesión."}), 401
        g.user_id = user_id
        return view(*args, **kwargs)

    return wrapper
