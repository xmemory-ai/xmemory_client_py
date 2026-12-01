from __future__ import annotations


from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from xmemory._exceptions import SchemaRejectedError, WriteRejectedError, XmemoryAPIError
from xmemory._models import _RawApiResponse
from xmemory._version import CLIENT_HEADER, client_identity

_T = TypeVar("_T", bound=BaseModel)


def _structured_error(payload: Any) -> tuple[str | None, str | None, dict[str, Any] | None]:
    """Extract ``(code, message, details)`` from an error body.

    Handles two server shapes: the schema-evolution
    ``{"status": "error", "error_type", "error_message", "details"}`` payload
    (where ``error_type`` is the structured code), and the standard
    ``{"errors": [{"code", "message"}]}`` envelope. Returns ``(None, None,
    None)`` if neither shape is present.
    """
    if not isinstance(payload, dict):
        return None, None, None
    if payload.get("status") == "error" and "error_type" in payload:
        details = payload.get("details")
        return (
            payload.get("error_type"),
            payload.get("error_message"),
            details if isinstance(details, dict) else None,
        )
    errors = payload.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        details = errors[0].get("details")
        return (
            errors[0].get("code"),
            errors[0].get("message"),
            details if isinstance(details, dict) else None,
        )
    return None, None, None


# The write calls (``write`` and ``write_async``, sync and async) say so with ``write``, never by their path, which an
# instance id can end like. Their ``VALIDATION_ERROR`` raises `WriteRejectedError`, and the response's ``warnings`` are
# the write's. Not ``write_status``: it answers ``VALIDATION_ERROR`` for a malformed write id, and reports a failed
# write in the status's ``error``.


def _api_error(
    message: str,
    *,
    write: bool,
    schema: bool = False,
    status: int | None,
    code: str | None,
    details: dict[str, Any] | None,
    retry_after: int | None,
) -> XmemoryAPIError:
    """The error to raise for a failed call: a `WriteRejectedError` for a ``write`` the server answered with
    ``VALIDATION_ERROR``, carrying ``details["rejection"]`` when that is an object; a `SchemaRejectedError` for a
    ``schema`` call whose error names its schema problem in ``details["error_code"]``; an `XmemoryAPIError`
    otherwise."""
    if code == "VALIDATION_ERROR" and write:
        rejection = details.get("rejection") if details is not None else None
        return WriteRejectedError(
            message,
            status=status,
            code=code,
            details=details,
            retry_after=retry_after,
            rejection=rejection if isinstance(rejection, dict) else None,
        )
    schema_code = details.get("error_code") if details is not None else None
    if schema and isinstance(schema_code, str):
        return SchemaRejectedError(
            message, status=status, code=code, details=details, retry_after=retry_after, schema_code=schema_code
        )
    return XmemoryAPIError(message, status=status, code=code, details=details, retry_after=retry_after)


def _with_envelope_warnings(api_resp: _RawApiResponse, item: Any, key: str = "warnings") -> Any:
    """``item`` with the response's ``warnings`` under ``key`` when the response carries some and the item none of its
    own there: a write's under ``warnings``, a schema change's under ``schema_notices``."""
    if api_resp.warnings and isinstance(item, dict) and key not in item:
        return {**item, key: api_resp.warnings}
    return item


def _raise_if_schema_error(payload: Any, resp: httpx.Response, path: str, *, schema: bool = False) -> None:
    """Raise the schema-evolution error a 2xx body carries, if it carries one.

    The schema-evolution endpoints answer an error as a bare
    ``{"status": "error", "error_type", ...}`` payload. A long-running call
    answers 200 before it finishes, so that payload can arrive on a 2xx
    response; it is raised here with its ``code`` and ``details``, exactly as
    on a non-2xx one.
    """
    if not (
        isinstance(payload, dict) and payload.get("status") == "error" and isinstance(payload.get("error_type"), str)
    ):
        return
    code, message, details = _structured_error(payload)
    raise _api_error(
        path + " failed: " + (message or str(code)),
        write=False,
        schema=schema,
        status=resp.status_code,
        code=code,
        details=details,
        retry_after=_retry_after_seconds(resp),
    )


def _retry_after_seconds(resp: httpx.Response) -> int | None:
    """Parse the integer ``Retry-After`` response header (seconds), if present.

    Only the delta-seconds form is recognised; an HTTP-date value yields
    ``None``. The server sends this on resettable rate-limit / quota responses.
    """
    raw = resp.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0, int(raw.strip()))
    except (TypeError, ValueError):
        return None


def _error_from_response(resp: httpx.Response, path: str, *, write: bool, schema: bool = False) -> XmemoryAPIError:
    """Build a structured :class:`XmemoryAPIError` from an error response."""
    code: str | None = None
    message: str | None = None
    details: dict[str, Any] | None = None
    try:
        if resp.text:
            code, message, details = _structured_error(resp.json())
    except Exception:
        pass
    if message is None:
        msg = "HTTP " + str(resp.status_code)
        detail = resp.text.strip() if resp.text else None
        if detail:
            msg = msg + " — " + detail
    else:
        msg = path + " failed: " + message
    return _api_error(
        msg,
        write=write,
        schema=schema,
        status=resp.status_code,
        code=code,
        details=details,
        retry_after=_retry_after_seconds(resp),
    )


def attribution_headers() -> dict[str, str]:
    """The identity header every request this library issues carries.

    Unconditional, and per request rather than set on the client: nothing else on the wire claims this
    field, so there is no caller intent to infer and no state to read back. A client you supplied gets
    the same header as one this library built, and neither one's ``User-Agent`` is touched.

    A fresh dict each call, because callers add ``Authorization`` to it.
    """
    return {CLIENT_HEADER: client_identity()}


class SyncTransport:
    """Synchronous HTTP transport with ApiResponse wrapper handling."""

    def __init__(
        self,
        client: httpx.Client,
        api_key: str | None,
        timeout: float,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = attribution_headers()
        if self._api_key:
            headers["Authorization"] = "Bearer " + self._api_key
        return headers

    def _parse(self, resp: httpx.Response, path: str, *, write: bool = False, schema: bool = False) -> _RawApiResponse:
        payload = resp.json() if resp.text else {}
        _raise_if_schema_error(payload, resp, path, schema=schema)
        parsed = _RawApiResponse.model_validate(payload)
        if parsed.errors:
            err = parsed.errors[0]
            raise _api_error(
                path + " failed: " + err.message,
                write=write,
                schema=schema,
                status=resp.status_code,
                code=err.code,
                details=err.details,
                retry_after=_retry_after_seconds(resp),
            )
        return parsed

    def request(
        self,
        method: str,
        path: str,
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
        write: bool = False,
        schema: bool = False,
    ) -> _RawApiResponse:
        t = timeout if timeout is not None else self.timeout
        try:
            json_data = body.model_dump(by_alias=True) if body is not None else None
            resp = self._client.request(
                method,
                path,
                json=json_data,
                params=params,
                headers=self._headers(),
                timeout=t,
            )
            resp.raise_for_status()
            return self._parse(resp, path, write=write, schema=schema)
        except XmemoryAPIError:
            raise
        except httpx.HTTPStatusError as e:
            raise _error_from_response(e.response, path, write=write, schema=schema) from e
        except httpx.ConnectError as e:
            raise XmemoryAPIError("Connection error: " + str(e)) from e
        except Exception as e:
            raise XmemoryAPIError("Unexpected error: " + str(e)) from e

    def request_one(
        self,
        method: str,
        path: str,
        response_type: type[_T],
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
        write: bool = False,
        schema: bool = False,
    ) -> _T:
        api_resp = self.request(method, path, body=body, params=params, timeout=timeout, write=write, schema=schema)
        if not api_resp.items:
            raise XmemoryAPIError(path + " returned no items")
        item = api_resp.items[0]
        if write or schema:
            item = _with_envelope_warnings(api_resp, item, "warnings" if write else "schema_notices")
        return response_type.model_validate(item)

    def request_list(
        self,
        method: str,
        path: str,
        response_type: type[_T],
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[_T]:
        api_resp = self.request(method, path, body=body, params=params, timeout=timeout)
        return [response_type.model_validate(item) for item in api_resp.items]

    def request_ids(
        self,
        method: str,
        path: str,
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[str]:
        return self.request(method, path, body=body, params=params, timeout=timeout).ids


class AsyncTransport:
    """Asynchronous HTTP transport with ApiResponse wrapper handling."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: str | None,
        timeout: float,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = attribution_headers()
        if self._api_key:
            headers["Authorization"] = "Bearer " + self._api_key
        return headers

    def _parse(self, resp: httpx.Response, path: str, *, write: bool = False, schema: bool = False) -> _RawApiResponse:
        payload = resp.json() if resp.text else {}
        _raise_if_schema_error(payload, resp, path, schema=schema)
        parsed = _RawApiResponse.model_validate(payload)
        if parsed.errors:
            err = parsed.errors[0]
            raise _api_error(
                path + " failed: " + err.message,
                write=write,
                schema=schema,
                status=resp.status_code,
                code=err.code,
                details=err.details,
                retry_after=_retry_after_seconds(resp),
            )
        return parsed

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
        write: bool = False,
        schema: bool = False,
    ) -> _RawApiResponse:
        t = timeout if timeout is not None else self.timeout
        try:
            json_data = body.model_dump(by_alias=True) if body is not None else None
            resp = await self._client.request(
                method,
                path,
                json=json_data,
                params=params,
                headers=self._headers(),
                timeout=t,
            )
            resp.raise_for_status()
            return self._parse(resp, path, write=write, schema=schema)
        except XmemoryAPIError:
            raise
        except httpx.HTTPStatusError as e:
            raise _error_from_response(e.response, path, write=write, schema=schema) from e
        except httpx.ConnectError as e:
            raise XmemoryAPIError("Connection error: " + str(e)) from e
        except Exception as e:
            raise XmemoryAPIError("Unexpected error: " + str(e)) from e

    async def request_one(
        self,
        method: str,
        path: str,
        response_type: type[_T],
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
        write: bool = False,
        schema: bool = False,
    ) -> _T:
        api_resp = await self.request(
            method, path, body=body, params=params, timeout=timeout, write=write, schema=schema
        )
        if not api_resp.items:
            raise XmemoryAPIError(path + " returned no items")
        item = api_resp.items[0]
        if write or schema:
            item = _with_envelope_warnings(api_resp, item, "warnings" if write else "schema_notices")
        return response_type.model_validate(item)

    async def request_list(
        self,
        method: str,
        path: str,
        response_type: type[_T],
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[_T]:
        api_resp = await self.request(method, path, body=body, params=params, timeout=timeout)
        return [response_type.model_validate(item) for item in api_resp.items]

    async def request_ids(
        self,
        method: str,
        path: str,
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[str]:
        return (await self.request(method, path, body=body, params=params, timeout=timeout)).ids
