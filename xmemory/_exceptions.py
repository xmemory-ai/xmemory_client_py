from __future__ import annotations

import copyreg
from typing import Any

from pydantic import BaseModel


class XmemoryAPIError(Exception):
    """Raised for any failed xmemory API call.

    ``status`` is the HTTP status code (when the failure came from the server).
    A long-running call answers 200 before it finishes, so its error can carry
    ``status == 200``: branch on ``code``, not on ``status``.
    ``code`` is the structured error code when the server returned one — for
    the schema-evolution endpoints this is the ``error_type`` discriminator
    (e.g. ``"stale_proposal_version"``, ``"dependency_closure_failed"``,
    ``"destructive_confirmation_required"``). ``details`` carries the optional
    structured ``details`` object the server attaches to some errors. Pattern
    match on ``code`` rather than parsing the message string (the same HTTP
    status can carry different codes). ``retry_after`` is populated only when
    the server
    sent a ``Retry-After`` response header in delta-seconds form (clamped to
    ``>= 0``); the HTTP-date form yields ``None``.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        retry_after: int | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details
        self.retry_after = retry_after


class WriteRejectedError(XmemoryAPIError):
    """Raised when the server answers a write with ``VALIDATION_ERROR``.

    It is an `XmemoryAPIError`, so code that catches that keeps catching
    this. ``rejection`` holds the server's structured details of the refused
    write when the response carries them, as a plain dict; ``None`` otherwise.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        retry_after: int | None = None,
        rejection: dict[str, Any] | None = None,
    ):
        super().__init__(message, status=status, code=code, details=details, retry_after=retry_after)
        self.rejection = rejection


class XmemoryHealthCheckError(XmemoryAPIError):
    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message, status=status)


#: The ``schema_code`` of a schema refused because an object in it has no primary key, or because the change would
#: empty one an object has: every object needs a ``primary_key``.
SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY = "xmd_object_primary_key_empty"


class SchemaRejectedError(XmemoryAPIError):
    """Raised when the server refuses a schema it was sent, in a create, a schema update or a dry run, and names the
    problem.

    It is an `XmemoryAPIError`, so code that catches that keeps catching this. ``schema_code`` is the server's code
    for the problem, as `SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY` is for an object with no primary key; the message
    says which part of the schema to fix, and ``details`` carries the server's structured details as sent.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        retry_after: int | None = None,
        schema_code: str = "",
    ):
        # The default lets a pickled error rebuild from its message alone; its state then restores ``schema_code``.
        super().__init__(message, status=status, code=code, details=details, retry_after=retry_after)
        self.schema_code = schema_code


#: The code of the note the server attaches to a schema change when a key field the schema left optional is, or in a
#: dry run would be, stored as required: every key field is required.
KEY_FIELDS_MADE_REQUIRED = "KEY_FIELDS_MADE_REQUIRED"


class XmemorySchemaNotice(UserWarning):
    """A note the server attached to a schema change (`create_instance`, `update_instance_schema`,
    `dry_run_migration`), raised as a Python warning so it is seen even where the call returns no result to carry it.
    ``code`` is the note's code, as `KEY_FIELDS_MADE_REQUIRED`; ``field`` the part of the schema it is about, when the
    server names one; ``result`` what the call returned. A create or an update has made its change when the notice is
    raised, and a dry run, which changes nothing, says what would be stored, so a caller whose warnings filter turns it
    into an error still has the instance handle or the result there. ``schema_notices`` holds every note of the call,
    as the server sent them, so a filter that raises the first loses none of the rest. ``result_id`` is the id
    the result carries, if any: a pickled notice, such as one a worker process hands its parent, keeps it and the rest,
    and keeps ``result`` when it is plain data (an update's or a dry run's), but not a create's instance handle, whose
    client does not cross processes."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        field: str | None = None,
        result: Any = None,
        result_id: str | None = None,
        schema_notices: list[Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.field = field
        self.result: Any = result
        self.schema_notices: list[Any] = list(schema_notices or [])
        carried = getattr(result, "id", None)
        self.result_id: str | None = (
            result_id if result_id is not None else carried if isinstance(carried, str) else None
        )


def _schema_notice(
    message: str,
    code: str | None,
    field: str | None,
    result_id: str | None,
    result: Any = None,
    schema_notices: list[Any] | None = None,
) -> XmemorySchemaNotice:
    return XmemorySchemaNotice(
        message, code=code, field=field, result=result, result_id=result_id, schema_notices=schema_notices
    )


def _reduce_schema_notice(notice: XmemorySchemaNotice) -> tuple[Any, ...]:
    # An update's or a dry run's result is a model of plain data and crosses with the notice; a create's instance
    # handle holds a live client and does not.
    result = notice.result if isinstance(notice.result, BaseModel) else None
    return (
        _schema_notice,
        (str(notice), notice.code, notice.field, notice.result_id, result, list(notice.schema_notices)),
    )


# Registered rather than a ``__reduce__``: pickle and multiprocessing's pickler both read ``copyreg``'s table first.
copyreg.pickle(XmemorySchemaNotice, _reduce_schema_notice)
