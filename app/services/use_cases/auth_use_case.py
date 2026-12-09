# ==========================================================================
# EJEMPLO (desactivado): caso de uso de autenticación (login con bloqueo por intentos en Redis, alta de usuarios).
# Ver la sección «Ejemplo incluido» del README para activarlo.
# Para usarlo, descomentá todo el archivo; si no lo necesitás, borralo.
# ==========================================================================
# import re
#
# from app_logger import logger
# from libs.auth import MAX_PASSWORD_BYTES, dummy_hash, hash_password, verify_password
# from services.use_cases.errors import (
#     AuthenticationError,
#     ConflictError,
#     TooManyRequestsError,
#     ValidationError,
# )
#
# USERNAME_PATTERN = re.compile(r"^[a-z0-9_.-]{3,32}$")
# MIN_PASSWORD_LENGTH = 8
# INVALID_CREDENTIALS = "Usuario o contraseña incorrectos."
#
#
# class AuthUseCase:
#     def __init__(self, users_repository, cache, max_login_attempts=5, lockout_seconds=900):
#         self.users = users_repository
#         self.cache = cache
#         self.max_login_attempts = max_login_attempts
#         self.lockout_seconds = lockout_seconds
#
#     def login(self, username, password):
#         username = self._normalize_username(username)
#         attempts_key = f"login_attempts:{username}"
#
#         attempts = int(self.cache.get(attempts_key) or 0)
#         if attempts >= self.max_login_attempts:
#             logger.warning("Login blocked for %s: too many attempts", username)
#             raise TooManyRequestsError("Demasiados intentos fallidos. Prueba más tarde.")
#
#         user = self.users.get_credentials_by_username(username) if username else None
#         password_hash = user["password_hash"] if user else dummy_hash()
#         if not verify_password(password, password_hash) or user is None:
#             self.cache.increment(attempts_key, self.lockout_seconds)
#             logger.info("Failed login for %s", username)
#             raise AuthenticationError(INVALID_CREDENTIALS)
#
#         self.cache.delete(attempts_key)
#         return {"id": user["id"], "username": user["username"]}
#
#     def get_user(self, user_id):
#         return self.users.get_by_id(user_id)
#
#     def create_user(self, username, password):
#         username = self._normalize_username(username)
#         if not USERNAME_PATTERN.match(username):
#             raise ValidationError(
#                 "El usuario debe tener entre 3 y 32 caracteres: letras, números, '_', '.' o '-'."
#             )
#         if len(password) < MIN_PASSWORD_LENGTH:
#             raise ValidationError(f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.")
#         if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
#             raise ValidationError(f"La contraseña no puede superar los {MAX_PASSWORD_BYTES} bytes.")
#
#         user = self.users.create(username, hash_password(password))
#         if user is None:
#             raise ConflictError(f"El usuario '{username}' ya existe.")
#
#         logger.info("User %s created", user["id"])
#         return user
#
#     @staticmethod
#     def _normalize_username(username):
#         return (username or "").strip().lower()
