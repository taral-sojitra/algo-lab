"""Errors the lab shows to the user. Every message says what to do next."""


class LabError(Exception):
    """A user-facing problem. The command line prints the message and exits with code 1."""


class SourceError(LabError):
    """A problem talking to a price data source."""


class TransientSourceError(SourceError):
    """A temporary failure (network, server) that is worth retrying."""


class SessionExpiredError(SourceError):
    """The broker session is missing or expired; the user must log in again."""
