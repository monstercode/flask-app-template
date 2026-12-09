"""Errores de negocio. web/server.py los traduce a códigos HTTP.

El mensaje se muestra al usuario final.
"""


class UseCaseError(Exception):
    pass


class ValidationError(UseCaseError):
    pass


class AuthenticationError(UseCaseError):
    pass


class ForbiddenError(UseCaseError):
    pass


class NotFoundError(UseCaseError):
    pass


class ConflictError(UseCaseError):
    pass


class TooManyRequestsError(UseCaseError):
    pass
