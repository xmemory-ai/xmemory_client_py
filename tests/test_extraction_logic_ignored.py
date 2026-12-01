"""``extraction_logic`` is accepted and ignored: no write or extract request carries it, and passing it prints a
deprecation notice."""

import inspect
import json
import uuid
from typing import Any

import httpx
import pytest
import respx

from xmemory import AsyncXmemoryClient, ExtractionLogic, XmemoryClient

BASE_URL = "https://api.xmemory.ai"
INSTANCE_ID = str(uuid.uuid4())
TEXT = "Bob is an engineer."
MUTATION: dict[str, Any] = {"object_mutation": {"object_type": "person", "create": {"values": {"name": "Bob"}}}}
METHODS = ["write", "write_async", "extract"]


@pytest.fixture(autouse=True)
def routes():
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as mock:
        for path in METHODS:
            mock.post(f"/instances/{INSTANCE_ID}/{path}", name=path).mock(
                return_value=httpx.Response(200, json={"ids": ["w-1"], "items": [{"write_id": "w-1"}], "errors": []})
            )
        yield mock


def _sent(routes: respx.MockRouter, path: str) -> dict[str, Any]:
    return json.loads(routes[path].calls.last.request.content)


async def _call(asynchronous: bool, method: str, *args: Any, **kwargs: Any) -> None:
    if asynchronous:
        async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
            await getattr(client.instance(INSTANCE_ID), method)(*args, **kwargs)
    else:
        with XmemoryClient(url=BASE_URL, api_key="test-api-key") as client:
            result = getattr(client.instance(INSTANCE_ID), method)(*args, **kwargs)
            assert not inspect.isawaitable(result)


CLIENTS = pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])


@CLIENTS
@pytest.mark.parametrize("method", METHODS)
async def test_a_text_request_never_sends_extraction_logic_and_warns_only_when_given_it(
    routes, capsys, asynchronous, method
):
    await _call(asynchronous, method, TEXT)
    assert "extraction_logic" not in _sent(routes, method)
    assert "DeprecationWarning" not in capsys.readouterr().err

    for logic in ExtractionLogic:
        await _call(asynchronous, method, TEXT, extraction_logic=logic)
        assert "extraction_logic" not in _sent(routes, method)
        assert _sent(routes, method)["text"] == TEXT
        err = capsys.readouterr().err
        assert "DeprecationWarning" in err and "extraction_logic" in err and "ignored" in err


@CLIENTS
@pytest.mark.parametrize("method", ["write", "write_async"])
async def test_a_structured_write_never_sends_extraction_logic_and_warns_only_when_given_it(
    routes, capsys, asynchronous, method
):
    await _call(asynchronous, method, structured_mutations=[MUTATION])
    assert "extraction_logic" not in _sent(routes, method)
    assert "DeprecationWarning" not in capsys.readouterr().err

    await _call(asynchronous, method, structured_mutations=[MUTATION], extraction_logic=ExtractionLogic.FAST)
    assert "extraction_logic" not in _sent(routes, method)
    assert _sent(routes, method)["structured_mutations"] == [MUTATION]
    assert "DeprecationWarning" in capsys.readouterr().err
