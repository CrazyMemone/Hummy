"""Domain exceptions surfaced as clean API responses."""

from __future__ import annotations


class HummyError(RuntimeError):
    status_code = 400

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class NotFoundError(HummyError):
    status_code = 404


class OperationError(HummyError):
    status_code = 409


class ConfigurationError(HummyError):
    status_code = 503
