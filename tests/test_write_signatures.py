"""The write methods' signatures leave out an undocumented argument, kept for the server's own use, and still take it.

Every call shape the write methods took with their documented arguments still type-checks (pyright reads this file)
and sends the body it sent before; a write given the undocumented argument still sends it.
Each write method is still taken where a callback typed to take both documented forms is asked for."""

import inspect
import json
import sys
import typing
import uuid
from typing import Any, Protocol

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


class _TakesEitherForm(Protocol):
    """A callback typed to take both documented write forms, as a caller may register one."""

    def __call__(
        self, text: str = "", *, structured_mutations: list[WriteMutation | dict[str, Any]] | None = None
    ) -> object: ...


def _registered(instance: InstanceAPI, async_instance: AsyncInstanceAPI) -> list[_TakesEitherForm]:
    """Each write method where such a callback is asked for: pyright checks that each one is taken."""
    return [instance.write, instance.write_async, async_instance.write, async_instance.write_async]


def _write_either(write: _TakesEitherForm, maybe: list[WriteMutation | dict[str, Any]] | None) -> object:
    """A write through such a callback, its mutations a list or None as the caller holds them, never narrowed."""
    return write("" if maybe is not None else TEXT, structured_mutations=maybe)


async def test_each_write_method_is_taken_where_a_callback_of_both_forms_is_asked_for(routes):
    mutations: list[WriteMutation | dict[str, Any]] = [MUTATION]
    with XmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
        async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as async_client:
            writes = _registered(client.instance(INSTANCE_ID), async_client.instance(INSTANCE_ID))
            for write, path in zip(writes, ["write", "write_async", "write", "write_async"]):
                for maybe, body in ((None, TEXT_BODY), (mutations, STRUCTURED_BODY)):
                    sent = _write_either(write, maybe)
                    if inspect.isawaitable(sent):
                        await sent
                    assert _sent(routes, path) == body


@pytest.mark.parametrize(
    "method",
    [InstanceAPI.write, InstanceAPI.write_async, AsyncInstanceAPI.write, AsyncInstanceAPI.write_async],
    ids=["write", "write_async", "async-write", "async-write_async"],
)
def test_one_signature_callers_see_takes_both_forms_as_the_implementation_does(method):
    """A callback typed to take both documented forms is checked against one signature at a time, so one signature
    callers see is the implementation's own without the undocumented argument."""
    if sys.version_info < (3, 11):
        pytest.skip("typing.get_overloads is new in Python 3.11")
    implementation = {name: one for name, one in inspect.signature(method).parameters.items() if name != "diff_engine"}
    assert any(dict(inspect.signature(one).parameters) == implementation for one in typing.get_overloads(method))


def test_every_sync_write_call_that_type_checked_before_still_does_and_sends_what_it_sent(routes):
    mutations: list[WriteMutation | dict[str, Any]] = [MUTATION]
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


async def test_every_async_write_call_that_type_checked_before_still_does_and_sends_what_it_sent(routes):
    mutations: list[WriteMutation | dict[str, Any]] = [MUTATION]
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
        await write_async(structured_mutations=[MUTATION], diff_engine=True)
        assert _sent(routes, path) == {**STRUCTURED_BODY, "use_diff_engine": True}


@pytest.mark.parametrize(
    "method",
    [InstanceAPI.write, InstanceAPI.write_async, AsyncInstanceAPI.write, AsyncInstanceAPI.write_async],
    ids=["write", "write_async", "async-write", "async-write_async"],
)
def test_the_write_signatures_callers_see_leave_out_the_undocumented_argument(method):
    if sys.version_info < (3, 11):
        pytest.skip("typing.get_overloads is new in Python 3.11")
    seen = typing.get_overloads(method)
    assert len(seen) == 2, "a structured write's signature and one that takes either form"
    assert [name for one in seen for name in inspect.signature(one).parameters if name == "diff_engine"] == []
    assert "diff_engine" in inspect.signature(method).parameters, "the implementation still takes it"
