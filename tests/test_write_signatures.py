"""The write methods' signatures leave out an undocumented argument, kept for the server's own use, and still take it.

Every call shape the write methods took with their documented arguments still type-checks (pyright reads this file)
and sends the body it sent before; a write given the undocumented argument still sends it."""

from __future__ import annotations

import inspect
import json
import sys
import uuid
from typing import Any

import httpx
import pytest
import respx

from xmemory import (
    AsyncInstanceAPI,
    AsyncXmemoryClient,
    ExtractionLogic,
    InstanceAPI,
    ScopeObject,
    WriteMutation,
    WriteScope,
    XmemoryClient,
)

BASE_URL = "https://api.xmemory.ai"
INSTANCE_ID = str(uuid.uuid4())
TEXT = "Bob is an engineer."
MUTATION: dict[str, Any] = {"object_mutation": {"object_type": "person", "create": {"values": {"name": "Bob"}}}}
# The body a text write sent before, and a structured one; the undocumented argument's field stays null unless it is
# given.
TEXT_BODY = {"text": TEXT, "extraction_logic": "fast", "use_diff_engine": None}
STRUCTURED_BODY = {"text": "", "extraction_logic": "fast", "use_diff_engine": None, "structured_mutations": [MUTATION]}


@pytest.fixture(autouse=True)
def routes():
    # A test may call one of the two routes, or neither.
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as mock:
        for path in ("write", "write_async"):
            mock.post(f"/instances/{INSTANCE_ID}/{path}", name=path).mock(
                return_value=httpx.Response(200, json={"ids": ["w-1"], "items": [{"write_id": "w-1"}], "errors": []})
            )
        yield mock


def _sent(routes: respx.MockRouter, path: str) -> dict[str, Any]:
    return json.loads(routes[path].calls.last.request.content)


def test_every_sync_write_call_that_type_checked_before_still_does_and_sends_what_it_sent(routes):
    mutations: list[WriteMutation | dict[str, Any]] = [MUTATION]
    maybe: list[WriteMutation | dict[str, Any]] | None = mutations
    scope = WriteScope(objects=[ScopeObject(type="Person", key={"name": "Bob"})])
    with XmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
        instance = client.instance(INSTANCE_ID)
        for path, write in (("write", instance.write), ("write_async", instance.write_async)):
            write(TEXT)
            assert _sent(routes, path) == TEXT_BODY
            write(text=TEXT, structured_mutations=None, extraction_logic=ExtractionLogic.FAST, timeout=5.0)
            assert _sent(routes, path) == TEXT_BODY
            write(TEXT, extraction_logic=ExtractionLogic.DEEP, scope=scope)
            assert _sent(routes, path)["extraction_logic"] == "deep" and "scope" in _sent(routes, path)
            write(structured_mutations=mutations)
            assert _sent(routes, path) == STRUCTURED_BODY
            write("", structured_mutations=mutations, extraction_logic=ExtractionLogic.FAST, timeout=5.0)
            assert _sent(routes, path) == STRUCTURED_BODY
            write(structured_mutations=maybe)
            assert _sent(routes, path) == STRUCTURED_BODY


async def test_every_async_write_call_that_type_checked_before_still_does_and_sends_what_it_sent(routes):
    mutations: list[WriteMutation | dict[str, Any]] = [MUTATION]
    maybe: list[WriteMutation | dict[str, Any]] | None = mutations
    scope = WriteScope(objects=[ScopeObject(type="Person", key={"name": "Bob"})])
    async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
        instance = client.instance(INSTANCE_ID)
        for path, write in (("write", instance.write), ("write_async", instance.write_async)):
            await write(TEXT)
            assert _sent(routes, path) == TEXT_BODY
            await write(text=TEXT, structured_mutations=None, extraction_logic=ExtractionLogic.FAST, timeout=5.0)
            assert _sent(routes, path) == TEXT_BODY
            await write(TEXT, extraction_logic=ExtractionLogic.DEEP, scope=scope)
            assert _sent(routes, path)["extraction_logic"] == "deep" and "scope" in _sent(routes, path)
            await write(structured_mutations=mutations)
            assert _sent(routes, path) == STRUCTURED_BODY
            await write("", structured_mutations=mutations, extraction_logic=ExtractionLogic.FAST, timeout=5.0)
            assert _sent(routes, path) == STRUCTURED_BODY
            await write(structured_mutations=maybe)
            assert _sent(routes, path) == STRUCTURED_BODY


@pytest.mark.parametrize("path", ["write", "write_async"])
async def test_a_write_given_the_undocumented_argument_still_sends_it(routes, path):
    with XmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
        write: Any = getattr(client.instance(INSTANCE_ID), path)
        write(TEXT, diff_engine=False)
        assert _sent(routes, path) == {**TEXT_BODY, "use_diff_engine": False}
        write(structured_mutations=[MUTATION], diff_engine=True)
        assert _sent(routes, path) == {**STRUCTURED_BODY, "use_diff_engine": True}
    async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
        write_async: Any = getattr(client.instance(INSTANCE_ID), path)
        await write_async(TEXT, diff_engine=False)
        assert _sent(routes, path) == {**TEXT_BODY, "use_diff_engine": False}


@pytest.mark.parametrize(
    "method",
    [InstanceAPI.write, InstanceAPI.write_async, AsyncInstanceAPI.write, AsyncInstanceAPI.write_async],
    ids=["write", "write_async", "async-write", "async-write_async"],
)
def test_the_write_signatures_callers_see_leave_out_the_undocumented_argument(method):
    if sys.version_info < (3, 11):
        pytest.skip("typing.get_overloads is new in Python 3.11")
    from typing import get_overloads

    seen = get_overloads(method)
    assert len(seen) == 2, "a text write's signature and a structured write's"
    assert [name for one in seen for name in inspect.signature(one).parameters if name == "diff_engine"] == []
    assert "diff_engine" in inspect.signature(method).parameters, "the implementation still takes it"
