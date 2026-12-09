# ==========================================================================
# EJEMPLO (desactivado): repositorio de usuarios (tabla users).
# Ver la sección «Ejemplo incluido» del README para activarlo.
# Para usarlo, descomentá todo el archivo; si no lo necesitás, borralo.
# ==========================================================================
# class UsersRepository:
#     def __init__(self, db):
#         self.db = db
#
#     def get_by_id(self, user_id):
#         rows = self.db.execute(
#             "SELECT id, username, created_at FROM users WHERE id = %(id)s",
#             {"id": user_id},
#         )
#         return rows[0] if rows else None
#
#     def get_credentials_by_username(self, username):
#         rows = self.db.execute(
#             "SELECT id, username, password_hash FROM users WHERE username = %(username)s",
#             {"username": username},
#         )
#         return rows[0] if rows else None
#
#     def create(self, username, password_hash):
#         """Devuelve el usuario creado, o None si el username ya existe."""
#         rows = self.db.execute(
#             """
#             INSERT INTO users (username, password_hash)
#             VALUES (%(username)s, %(password_hash)s)
#             ON CONFLICT (username) DO NOTHING
#             RETURNING id, username, created_at
#             """,
#             {"username": username, "password_hash": password_hash},
#         )
#         return rows[0] if rows else None
