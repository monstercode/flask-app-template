# ==========================================================================
# EJEMPLO (desactivado): modelo de petición del login.
# Ver la sección «Ejemplo incluido» del README para activarlo.
# Para usarlo, descomentá todo el archivo; si no lo necesitás, borralo.
# ==========================================================================
# from dataclasses import dataclass
#
# from routes.api_models.requests import json_body, required_str
#
#
# @dataclass(frozen=True)
# class LoginRequest:
#     username: str
#     password: str
#
#     @classmethod
#     def from_request(cls):
#         payload = json_body()
#         return cls(
#             username=required_str(payload, "username", max_length=64),
#             password=required_str(payload, "password", max_length=1024),
#         )
