"""Errors caused by the request rather than by a bug. The API shows them to the user."""


class DomainError(ValueError):
    pass


class NotFoundError(DomainError):
    pass
