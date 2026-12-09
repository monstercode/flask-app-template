# ==========================================================================
# EJEMPLO (desactivado): comando CLI para crear usuarios (APP_PROCESS=create_user).
# Ver la sección «Ejemplo incluido» del README para activarlo.
# Para usarlo, descomentá todo el archivo; si no lo necesitás, borralo.
# ==========================================================================
# """Crea un usuario. Pide la contraseña sin mostrarla.
#
# Uso:
#     python commands/create_user.py [username]
#
# Sin TTY (CI, scripts) se puede pasar la contraseña por la variable NEW_USER_PASSWORD.
# """
# import getpass
# import os
# import sys
#
# import _bootstrap  # noqa: F401
#
# from app_logger import logger
# from app_services import services
# from services.use_cases.errors import UseCaseError
#
#
# def read_password():
#     password = os.getenv("NEW_USER_PASSWORD")
#     if password:
#         return password
#     password = getpass.getpass("Contraseña: ")
#     if password != getpass.getpass("Repite la contraseña: "):
#         sys.exit("Las contraseñas no coinciden.")
#     return password
#
#
# def main():
#     username = sys.argv[1] if len(sys.argv) > 1 else input("Usuario: ")
#     password = read_password()
#
#     with logger.context(execution="cli:create_user"):
#         try:
#             user = services.get("use_cases.auth").create_user(username, password)
#         except UseCaseError as error:
#             sys.exit(str(error))
#
#     print(f"Usuario '{user['username']}' creado (id {user['id']}).")
#
#
# if __name__ == "__main__":
#     main()
