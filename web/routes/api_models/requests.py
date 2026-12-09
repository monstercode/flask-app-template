"""Helpers genéricos para parsear el body y el query string.

Lanzan RequestValidationError (-> HTTP 400) cuando la entrada está mal formada.
Aquí solo se valida forma y tipos; las reglas de negocio van en los casos de uso.
"""
from flask import request


class RequestValidationError(Exception):
    pass


def json_body():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise RequestValidationError("El cuerpo de la petición debe ser un objeto JSON.")
    return payload


def optional_str(source, key, max_length=1000):
    value = source.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise RequestValidationError(f"El campo '{key}' debe ser un texto.")
    if len(value) > max_length:
        raise RequestValidationError(f"El campo '{key}' es demasiado largo (máx. {max_length}).")
    return value


def required_str(source, key, max_length=1000):
    value = optional_str(source, key, max_length)
    if value is None or not value.strip():
        raise RequestValidationError(f"El campo '{key}' es obligatorio.")
    return value


def optional_int(source, key, minimum=None, maximum=None, default=None):
    value = source.get(key)
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise RequestValidationError(f"El campo '{key}' debe ser un número entero.")
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise RequestValidationError(f"El campo '{key}' debe ser un número entero.") from None
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise RequestValidationError(f"El campo '{key}' está fuera de rango.")
    return value


def pagination(default_limit=50, max_limit=200):
    limit = optional_int(request.args, "limit", minimum=1, maximum=max_limit, default=default_limit)
    offset = optional_int(request.args, "offset", minimum=0, default=0)
    return limit, offset
