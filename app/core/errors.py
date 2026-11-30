"""Kinds of business error, shared by every feature.

A feature's errors subclass one of these (InstrumentNotFound(NotFound)), and
the one exception handler in app/main.py turns the kind into a status code.
The kinds follow HTTP's categories, not features, but import nothing from
HTTP, so services stay usable from a CLI or a job. Add a kind only for a
genuinely new category; feature-specific errors live in the feature.
"""


class DomainError(Exception):
    """Base for every business error. Raised bare, it becomes a 400."""


class NotFound(DomainError):
    """The thing the request addresses doesn't exist."""


class Conflict(DomainError):
    """The request clashes with stored data (a duplicate, a file already loaded)."""


class InvalidInput(DomainError):
    """Well-formed input that breaks a business rule or refers to missing data."""
