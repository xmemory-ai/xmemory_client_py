"""How schema text is sent, and what a refused write raises.

Text passed as ``SchemaType.YML`` is sent as it is, and text passed as ``SchemaType.JSON`` is refused before any request
with how to convert it, as the server refuses JSON Schema; JSON Schema sent with no type named emits a
``DeprecationWarning``. With no type named, an XMD schema written as JSON is
sent as XMD, as the decoded mapping; any other JSON text, a JSON Schema using ``objects`` as an annotation among it, as
JSON Schema, with the warning; and text that is no JSON, a bare ``NaN`` or ``Infinity`` making it so, as it is. A write
the server answers with ``VALIDATION_ERROR`` raises ``WriteRejectedError``, an ``XmemoryAPIError``, carrying the
server's ``rejection`` when it sends one; every other failure raises what it raised before. Write results carry the
server's ``warnings``, the result item's own when it has that key and the response's otherwise, empty when it sends
none.
"""

import json
import sys
import uuid
import warnings
from collections.abc import Iterator

import httpx
import pytest
import respx

from xmemory import (
    AsyncXmemoryClient,
    SchemaType,
    WriteRejectedError,
    XmemoryAPIError,
    XmemoryClient,
    XmemorySchemaNotice,
)

CLUSTER_ID = str(uuid.uuid4())
INSTANCE_ID = str(uuid.uuid4())
BASE_URL = "https://api.xmemory.ai"

XMD_AS_JSON = json.dumps({"objects": {"Gadget": {"fields": {"label": {"type": "str"}}, "primary_key": ["label"]}}})
JSON_SCHEMA = json.dumps({"type": "object", "properties": {"label": {"type": "string"}}, "required": ["label"]})
DEPRECATED = "JSON Schema input is deprecated: send an XMD schema (SchemaType.YML) instead."

# A rejection object with invented keys and values: the library passes it on as it is.
REJECTION = {"summary": "An invented summary.", "entries": [{"kind": "invented", "label": "Gizmo"}]}


def _ok(items: list[dict]) -> dict:
    return {"ids": [str(uuid.uuid4()) for _ in items], "items": items, "errors": []}


def _error(code: str, message: str, **extra: object) -> dict:
    return {"ids": [], "items": [], "errors": [{"code": code, "message": message, **extra}]}


@pytest.fixture(autouse=True)
def api(request: pytest.FixtureRequest):
    # A test marked ``unsent`` mocks the route its refused call must never reach, so that route goes uncalled.
    with respx.mock(base_url=BASE_URL, assert_all_called=request.node.get_closest_marker("unsent") is None) as mock:
        yield mock


@pytest.fixture()
def client():
    with XmemoryClient(url=BASE_URL, api_key="test-api-key") as c:
        yield c


@pytest.fixture()
async def async_client():
    async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as c:
        yield c


def _sent_schema(route: respx.Route) -> dict:
    return json.loads(route.calls.last.request.content)["instance_schema"]


def _instance_created(api: respx.MockRouter) -> respx.Route:
    return api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(201, json=_ok([{"id": INSTANCE_ID, "cluster_id": CLUSTER_ID, "name": "inst"}]))
    )


# ---------------------------------------------------------------------------
# Schema input
# ---------------------------------------------------------------------------


def test_an_xmd_schema_written_as_json_is_sent_as_xmd_as_the_decoded_mapping_without_a_warning(api, client):
    route = _instance_created(api)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.admin.create_instance(CLUSTER_ID, "inst", XMD_AS_JSON)
    assert _sent_schema(route) == {"yml": {"value": json.loads(XMD_AS_JSON)}, "json_schema": None}


def test_xmd_written_as_json_reaches_the_schema_with_every_value_as_json_gave_it(api, client):
    """A YAML reader refuses JSON's tab indentation and keeps an escaped emoji as two surrogates: the decoded mapping
    carries both as JSON gave them."""
    gadget = {"fields": {"label": {"type": "str", "default": "\U0001f527 spanner"}}, "primary_key": ["label"]}
    schema = {"objects": {"Gadget": gadget}}
    text = json.dumps(schema, indent="\t")
    route = _instance_created(api)
    client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": {"value": schema}, "json_schema": None}


XMD_OBJECTS = json.loads(XMD_AS_JSON)["objects"]
# Each of a JSON Schema's root keywords, alone beside object types shaped as XMD's: that keyword alone decides.
ROOT_KEYWORDS = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.com/gadget.schema.json",
    "type": "object",
    "properties": {"label": {"type": "string"}},
    "$defs": {"gadget": {"type": "object"}},
    "definitions": {"gadget": {"type": "object"}},
    "allOf": [{"type": "object"}],
    "anyOf": [{"type": "object"}],
    "oneOf": [{"type": "object"}],
    "not": {"type": "array"},
    "$ref": "#/$defs/gadget",
    "if": {"required": ["label"]},
    "then": {"required": ["label"]},
    "else": {"required": ["label"]},
    "required": ["label"],
    "additionalProperties": False,
}


@pytest.mark.parametrize(
    "document",
    [
        {"type": "object", "properties": {"label": {"type": "string"}}, "objects": "generator metadata"},
        {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object", "objects": {}},
        {"$defs": {"label": {"type": "string"}}, "objects": {"source": "CRM"}},
        *({keyword: value, "objects": XMD_OBJECTS} for keyword, value in ROOT_KEYWORDS.items()),
        {
            "patternProperties": {"^customer_": {"type": "object", "properties": {"email": {"type": "string"}}}},
            "objects": {"Entry": {"fields": {"id": {"type": "str"}}, "primary_key": ["id"]}},
            "relations": {},
        },
        {"objects": {"source": "CRM"}},
        {"objects": {**XMD_OBJECTS, "source": "CRM"}},
        {"objects": {"Gadget": {"label": "a mapping without fields"}}},
        {"objects": {}},
        {"title": "Gadget", "description": "Neither objects nor a keyword."},
        {"objects": {}, "relations": []},
        {"objects": {**XMD_OBJECTS, "source": "CRM"}, "relations": {}},
        {"relations": {}},
        {"xmd_version": "v1", "type": "object", "properties": {"label": {"type": "string"}}},
        {"xmd_version": "v1", "objects": "Gadget notes"},
        {"xmd_version": "v1", "objects": ["Gadget"]},
        {"objects": {"Gadget": {"description": "metadata"}}, "relations": []},
    ],
    ids=[
        "properties and type",
        "$schema and type",
        "$defs",
        *(f"{keyword} alone" for keyword in ROOT_KEYWORDS),
        "patternProperties beside XMD objects and relations",
        "objects not mappings",
        "objects mixing a type and a string",
        "no fields",
        "empty objects",
        "no objects",
        "relations that is no map",
        "objects mixing a type and a string beside relations",
        "relations without objects",
        "xmd_version beside a JSON Schema's keywords",
        "xmd_version beside objects that is text",
        "xmd_version beside objects that is a list",
        "a type without fields beside relations that is no map",
    ],
)
def test_a_json_schema_using_objects_as_an_annotation_keeps_the_json_schema_route(api, client, document):
    text = json.dumps(document)
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning):
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


@pytest.mark.parametrize(
    "schema",
    [
        {"xmd_version": "v1", "objects": {"Widget": {"description": "Its fields are still to come."}}},
        {"objects": {**XMD_OBJECTS, "Widget": {"description": "Its fields are still to come."}}},
        {"objects": {"Widget": {"description": "Its fields are still to come."}}, "relations": {}},
    ],
    ids=["xmd_version", "one object without fields", "both maps, a type still missing fields"],
)
def test_xmd_signed_by_its_version_one_object_with_fields_or_both_its_maps_is_sent_as_xmd(api, client, schema):
    """A document with ``xmd_version``, one whose object types include one with ``fields``, or one giving both
    ``objects`` and ``relations``, is routed as XMD, as the request shows: an object still missing its ``fields`` goes
    to XMD's own validation of it, not to the JSON Schema converter. The stub answers 201, so this checks the routing,
    not what the server answers."""
    route = _instance_created(api)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.admin.create_instance(CLUSTER_ID, "inst", json.dumps(schema))
    assert _sent_schema(route) == {"yml": {"value": schema}, "json_schema": None}


_SCHEMA_CALLS = ["create_instance", "update_instance_schema", "dry_run_migration"]


def _schema_route(api: respx.MockRouter, call: str) -> respx.Route:
    if call == "create_instance":
        return _instance_created(api)
    if call == "update_instance_schema":
        return api.put(f"/instances/{INSTANCE_ID}/schema").mock(
            return_value=httpx.Response(200, json=_ok([{"id": INSTANCE_ID, "cluster_id": CLUSTER_ID, "name": "inst"}]))
        )
    return api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok([{"instance_id": INSTANCE_ID, "current_version": 1}]))
    )


def _schema_args(call: str, text: str) -> tuple:
    return (CLUSTER_ID, "inst", text) if call == "create_instance" else (INSTANCE_ID, text)


_OBJECTLESS = [
    {"objects": {}, "relations": {}},
    {"title": "Bootstrap", "objects": {}, "relations": {}},
    {"description": "A registry of gadgets, each with a label.", "objects": {}, "relations": {}},
    {"xmd_version": "v1"},
]
_OBJECTLESS_IDS = ["both maps empty", "a title beside empty maps", "a description beside empty maps", "a version alone"]


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("schema", _OBJECTLESS, ids=_OBJECTLESS_IDS)
def test_a_schema_with_no_object_type_keeps_the_json_schema_route(api, client, schema, call):
    """With no object type there is no XMD schema to store as written, so the text goes by the JSON Schema route, as
    before."""
    text = json.dumps(schema)
    route = _schema_route(api, call)
    with pytest.warns(DeprecationWarning):
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("schema", _OBJECTLESS, ids=_OBJECTLESS_IDS)
async def test_the_async_calls_keep_the_json_schema_route_for_a_schema_with_no_object_type(
    api, async_client, schema, call
):
    text = json.dumps(schema)
    route = _schema_route(api, call)
    with pytest.warns(DeprecationWarning):
        await getattr(async_client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


@pytest.mark.parametrize("text", ["true", "[]", "12"], ids=["true", "a list", "a number"])
def test_json_whose_root_is_no_object_keeps_the_json_schema_route(api, client, text):
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning):
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


def test_json_nested_too_deeply_to_decode_keeps_the_json_schema_route(api, client):
    text = '{"objects": {}, "examples": ' + "[" * 100_000 + "]" * 100_000 + "}"
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning):
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


def test_a_json_schema_with_no_type_is_still_sent_as_json_schema_and_warns_once(api, client):
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning) as caught:
        client.admin.create_instance(CLUSTER_ID, "inst", JSON_SCHEMA)
    assert [str(warning.message) for warning in caught] == [DEPRECATED]
    # Pointed at the caller's line, so the default filters show it in a script run directly.
    assert caught[0].filename == __file__
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": JSON_SCHEMA}}


# Text a caller names as JSON is refused before any request whatever it holds, as the server refuses JSON Schema: an XMD
# schema written as JSON among it, one with a field format XMD does not take, one holding a lone surrogate, and one
# holding a bare NaN.
_NAMED_JSON = [
    XMD_AS_JSON,
    json.dumps(
        {
            "description": "A registry of gadgets.",
            "objects": {
                "Gadget": {
                    "fields": {"sku": {"type": "str", "format": {"kind": "metadata"}}},
                    "primary_key": ["sku"],
                }
            },
            "relations": {},
        }
    ),
    '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "default": "a\\ud800b"}}}}, "relations": {}}',
    '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "default": NaN}}}}, "relations": {}}',
]
_NAMED_JSON_IDS = ["xmd written as json", "a field format xmd does not take", "a lone surrogate", "a bare nan"]


# What a schema named ``SchemaType.JSON`` raises: the server's own refusal of JSON Schema, in the client's terms.
JSON_REFUSED = (
    "JSON Schema is no longer accepted: pass the schema as XMD (SchemaType.YML, or XMD written as JSON with no type). "
    "To convert a JSON Schema, run `xmemcli xmd convert <file> --key TYPE=FIELD` (xmemcli 3.0.0 or later), stating "
    "each object type's key."
)


@pytest.mark.unsent
@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("text", _NAMED_JSON, ids=_NAMED_JSON_IDS)
def test_text_named_json_is_refused_before_any_request_with_how_to_convert_it(api, client, text, call):
    route = _schema_route(api, call)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ValueError) as refused:
            getattr(client.admin, call)(*_schema_args(call, text), SchemaType.JSON)
    assert str(refused.value) == JSON_REFUSED
    assert not route.called
    assert [warning.category for warning in caught] == []


@pytest.mark.unsent
@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("text", _NAMED_JSON, ids=_NAMED_JSON_IDS)
async def test_the_async_calls_refuse_text_named_json_before_any_request(api, async_client, text, call):
    route = _schema_route(api, call)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ValueError) as refused:
            await getattr(async_client.admin, call)(*_schema_args(call, text), SchemaType.JSON)
    assert str(refused.value) == JSON_REFUSED
    assert not route.called
    assert [warning.category for warning in caught] == []


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
def test_text_named_yml_is_sent_as_yml_text_whatever_it_holds(api, client, call):
    """XMD written as JSON, named ``SchemaType.YML``, goes as the text it is, never decoded."""
    route = _schema_route(api, call)
    getattr(client.admin, call)(*_schema_args(call, XMD_AS_JSON), SchemaType.YML)
    assert _sent_schema(route) == {"yml": {"value": XMD_AS_JSON}, "json_schema": None}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
async def test_the_async_calls_send_text_named_yml_as_yml_text_whatever_it_holds(api, async_client, call):
    route = _schema_route(api, call)
    await getattr(async_client.admin, call)(*_schema_args(call, XMD_AS_JSON), SchemaType.YML)
    assert _sent_schema(route) == {"yml": {"value": XMD_AS_JSON}, "json_schema": None}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
def test_text_that_is_no_json_with_no_type_named_is_sent_as_it_is(api, client, call):
    """With no type named, text that is no JSON goes as XMD text, as ``SchemaType.YML`` sends it."""
    text = "objects:\n  Gadget:\n    fields:\n      label: {type: str}\n"
    route = _schema_route(api, call)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": {"value": text}, "json_schema": None}


# JSON has no NaN or infinity token, though Python's decoder takes them, and a YAML loader reads each as a string.
_BARE_CONSTANTS = ["NaN", "Infinity", "-Infinity"]


def _flow_yaml_with(token: str) -> str:
    """Flow YAML, JSON but for ``token`` standing bare as a field's default."""
    return (
        '{"objects": {"Gauge": {"fields": {"id": {"type": "str"}, "label": {"type": "str", "default": '
        + token
        + '}}, "primary_key": ["id"]}}, "relations": {}}'
    )


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("token", _BARE_CONSTANTS)
def test_text_holding_a_bare_nan_or_infinity_with_no_type_named_is_sent_as_it_is(api, client, token, call):
    """Text holding a bare ``NaN`` or ``Infinity`` is no JSON, so with no type named it goes as XMD text, as
    ``SchemaType.YML`` sends it, without a warning."""
    text = _flow_yaml_with(token)
    route = _schema_route(api, call)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": {"value": text}, "json_schema": None}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("token", _BARE_CONSTANTS)
async def test_the_async_calls_send_text_holding_a_bare_nan_or_infinity_as_it_is(api, async_client, token, call):
    text = _flow_yaml_with(token)
    route = _schema_route(api, call)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        await getattr(async_client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": {"value": text}, "json_schema": None}


def test_text_holding_a_bare_nan_beside_a_lone_surrogate_is_sent_as_it_is(api, client):
    """The refusal of a lone surrogate is for XMD written as JSON: text a bare ``NaN`` makes no JSON goes as XMD text,
    as ``SchemaType.YML`` sends it."""
    text = (
        '{"objects": {"Gauge": {"fields": {"label": {"type": "str", "default": NaN, "description": "a\\ud800b"}}}}, '
        '"relations": {}}'
    )
    route = _instance_created(api)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": {"value": text}, "json_schema": None}


def test_xmd_written_as_json_with_a_number_json_cannot_write_back_keeps_the_json_schema_route(api, client):
    """``1e400`` decodes to infinity, which could not go back into the request, so the text is sent as it is, by the
    JSON Schema route."""
    text = '{"objects": {"Gauge": {"fields": {"reading": {"type": "float", "x-limit": 1e400}}}}, "relations": {}}'
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning):
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


# Past the digit limit CPython converts an integer string within (4300 by default).
_LONG_INT = "9" * 5000


@pytest.fixture
def default_int_digit_limit() -> Iterator[None]:
    """CPython's default digit limit for converting an integer string, whatever ``PYTHONINTMAXSTRDIGITS`` set, put back
    after; an interpreter with no limit converts ``_LONG_INT``, so the cases that need one are skipped there."""
    getter = getattr(sys, "get_int_max_str_digits", None)
    setter = getattr(sys, "set_int_max_str_digits", None)
    if getter is None or setter is None:
        pytest.skip("this interpreter converts an integer string of any length")
    before = getter()
    setter(4300)
    try:
        yield
    finally:
        setter(before)


@pytest.mark.usefixtures("default_int_digit_limit")
def test_xmd_written_as_json_with_an_integer_too_long_to_convert_keeps_the_json_schema_route(api, client):
    """An integer the interpreter will not convert from that many digits could not go back into the request as a
    number, so the text is sent as it is, by the JSON Schema route."""
    text = (
        '{"objects": {"Gauge": {"fields": {"serial": {"type": "int", "x-limit": ' + _LONG_INT + '}}}}, "relations": {}}'
    )
    route = _instance_created(api)
    with pytest.warns(DeprecationWarning):
        client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


@pytest.mark.usefixtures("default_int_digit_limit")
@pytest.mark.parametrize("call", ["create_instance", "update_instance_schema", "dry_run_migration"])
def test_a_lone_surrogate_beside_an_integer_too_long_to_convert_is_still_refused(api, client, call):
    """The integer keeps its text, so the rest of the document is still read: the lone surrogate beside it is refused,
    and the text is not sent by the JSON Schema route."""
    text = (
        '{"objects": {"Gauge": {"description": "a\\ud800b", "fields": {"serial": {"type": "int", "x-limit": '
        + _LONG_INT
        + '}}}}, "relations": {}}'
    )
    target = CLUSTER_ID if call == "create_instance" else INSTANCE_ID
    args = (target, "inst", text) if call == "create_instance" else (target, text)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValueError, match="unpaired UTF-16 surrogate"):
            getattr(client.admin, call)(*args)


# The most mappings and lists deep an XMD schema written as JSON goes as XMD, its root mapping counting as one; a
# deeper one keeps the JSON Schema route.
_DEEPEST_XMD = 64


def _nested_xmd(depth: int, *, description: str = "A gauge.", inner: str = "", mappings: bool = False) -> str:
    """An XMD schema written as JSON nesting *depth* mappings and lists: a field's default holds lists inside lists, or
    with *mappings* mappings inside mappings, the first of them at the sixth level (root, ``objects``, the type,
    ``fields``, the field, its ``default``), the innermost holding *inner*."""
    levels = depth - 5
    if mappings:
        default = '{"k": ' * (levels - 1) + "{" + inner + "}" + "}" * (levels - 1)
    else:
        default = "[" * levels + inner + "]" * levels
    return (
        '{"objects": {"Gauge": {"description": "' + description + '", "fields": {"reading": {"type": "json", '
        '"default": ' + default + '}}}}, "relations": {}}'
    )


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize(
    ("inner", "mappings"),
    [("", False), ("1", False), ("", True)],
    ids=["an empty list innermost", "a number innermost", "mappings only"],
)
def test_xmd_nested_64_levels_goes_as_xmd(api, client, inner, mappings, call):
    """A value inside the deepest list is no level of its own."""
    text = _nested_xmd(_DEEPEST_XMD, inner=inner, mappings=mappings)
    route = _schema_route(api, call)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": {"value": json.loads(text)}, "json_schema": None}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize("mappings", [False, True], ids=["lists", "mappings only"])
def test_xmd_nested_past_64_levels_keeps_the_json_schema_route(api, client, mappings, call):
    """A document nested more than 64 mappings and lists deep is sent as its text, by the JSON Schema route."""
    text = _nested_xmd(_DEEPEST_XMD + 1, mappings=mappings)
    route = _schema_route(api, call)
    with pytest.warns(DeprecationWarning):
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


_UNPAIRED = [
    '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "default": "\\ud83d"}}}}, "relations": {}}',
    '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "default": "a\ud800b"}}}}, "relations": {}}',
    '{"objects": {"Gad\udc00get": {"fields": {"label": {"type": "str"}}}}, "relations": {}}',
    '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "enum": ["open", "a\\ud800b"]}}}}, "relations": {}}',
]
_UNPAIRED_IDS = ["escaped", "as a character", "in a type's name", "in an enum's values"]


@pytest.mark.parametrize("call", ["create_instance", "update_instance_schema", "dry_run_migration"])
@pytest.mark.parametrize("text", _UNPAIRED, ids=_UNPAIRED_IDS)
def test_xmd_written_as_json_holding_a_lone_surrogate_is_refused_before_any_request(api, client, text, call):
    """A lone surrogate, in a value or a name, escaped or as a character, is refused, since it is not valid text: no
    route is mocked, so any request would fail otherwise."""
    target = CLUSTER_ID if call == "create_instance" else INSTANCE_ID
    args = (target, "inst", text) if call == "create_instance" else (target, text)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValueError, match="unpaired UTF-16 surrogate"):
            getattr(client.admin, call)(*args)


@pytest.mark.parametrize("call", ["create_instance", "update_instance_schema", "dry_run_migration"])
def test_a_lone_surrogate_beside_a_number_past_a_floats_range_is_still_refused(api, client, call):
    """The refusal is the lone surrogate's whatever else the document holds: a number JSON cannot write back beside it
    does not send the text by the JSON Schema route."""
    text = (
        '{"objects": {"Gauge": {"description": "a\\ud800b", '
        '"fields": {"reading": {"type": "float", "x-limit": 1e400}}}}, "relations": {}}'
    )
    target = CLUSTER_ID if call == "create_instance" else INSTANCE_ID
    args = (target, "inst", text) if call == "create_instance" else (target, text)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValueError, match="unpaired UTF-16 surrogate"):
            getattr(client.admin, call)(*args)


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
@pytest.mark.parametrize(
    "text",
    [
        '{"description": "a\\ud800b", "objects": {}, "relations": {}}',
        _nested_xmd(_DEEPEST_XMD + 1, description="a\\ud800b"),
        _nested_xmd(100_005, description="a\\ud800b"),
    ],
    ids=["no object type", "nested past 64 levels", "nested too deeply to decode"],
)
def test_a_lone_surrogate_in_text_that_keeps_the_json_schema_route_is_sent_as_json_schema(api, client, text, call):
    """The refusal is for a schema that would go as XMD: text that keeps the JSON Schema route goes as JSON Schema,
    whatever it holds."""
    route = _schema_route(api, call)
    with pytest.warns(DeprecationWarning):
        getattr(client.admin, call)(*_schema_args(call, text))
    assert _sent_schema(route) == {"yml": None, "json_schema": {"value": text}}


@pytest.mark.parametrize("text", _UNPAIRED, ids=_UNPAIRED_IDS)
async def test_the_async_create_refuses_xmd_written_as_json_holding_a_lone_surrogate(api, async_client, text):
    with pytest.raises(ValueError, match="unpaired UTF-16 surrogate"):
        await async_client.admin.create_instance(CLUSTER_ID, "inst", text)


def test_xmd_written_as_json_with_a_surrogate_pair_is_sent_as_xmd(api, client):
    """A pair escaped in the text decodes to the one character it writes, which goes as it is."""
    text = (
        '{"objects": {"Gadget": {"fields": {"label": {"type": "str", "default": "\\ud83d\\ude00"}}}}, "relations": {}}'
    )
    route = _instance_created(api)
    client.admin.create_instance(CLUSTER_ID, "inst", text)
    assert _sent_schema(route) == {"yml": {"value": json.loads(text)}, "json_schema": None}


@pytest.mark.unsent
def test_text_that_is_not_json_named_json_is_refused_before_any_request_too(api, client):
    route = _instance_created(api)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ValueError) as refused:
            client.admin.create_instance(CLUSTER_ID, "inst", "not json at all", SchemaType.JSON)
    assert str(refused.value) == JSON_REFUSED
    assert not route.called
    assert [warning.category for warning in caught] == []


def test_yml_text_is_sent_as_before_without_a_warning(api, client):
    route = _instance_created(api)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.admin.create_instance(CLUSTER_ID, "inst", "objects: {}", SchemaType.YML)
    assert _sent_schema(route) == {"yml": {"value": "objects: {}"}, "json_schema": None}


def test_the_schema_update_and_its_dry_run_send_xmd_as_json_as_xmd(api, client):
    updated = api.put(f"/instances/{INSTANCE_ID}/schema").mock(
        return_value=httpx.Response(200, json=_ok([{"id": INSTANCE_ID, "cluster_id": CLUSTER_ID, "name": "inst"}]))
    )
    dry_run = api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok([{"instance_id": INSTANCE_ID, "current_version": 1}]))
    )
    client.admin.update_instance_schema(INSTANCE_ID, XMD_AS_JSON)
    client.admin.dry_run_migration(INSTANCE_ID, XMD_AS_JSON)
    assert _sent_schema(updated) == {"yml": {"value": json.loads(XMD_AS_JSON)}, "json_schema": None}
    assert _sent_schema(dry_run) == {"yml": {"value": json.loads(XMD_AS_JSON)}, "json_schema": None}


@pytest.mark.parametrize("call", _SCHEMA_CALLS)
async def test_the_async_calls_send_xmd_as_json_as_xmd(api, async_client, call):
    route = _schema_route(api, call)
    await getattr(async_client.admin, call)(*_schema_args(call, XMD_AS_JSON))
    assert _sent_schema(route) == {"yml": {"value": json.loads(XMD_AS_JSON)}, "json_schema": None}


# ---------------------------------------------------------------------------
# Write rejection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [400, 200])
def test_a_write_refused_with_validation_error_raises_write_rejected_error_with_its_rejection(api, client, status):
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(
            status,
            json=_error("VALIDATION_ERROR", "An invented refusal.", details={"rejection": REJECTION, "hint": "x"}),
            headers={"Retry-After": "7"},
        )
    )
    with pytest.raises(WriteRejectedError) as raised:
        client.instance(INSTANCE_ID).write("A teal gadget.")
    assert isinstance(raised.value, XmemoryAPIError)
    assert raised.value.code == "VALIDATION_ERROR"
    assert "An invented refusal." in str(raised.value)
    assert raised.value.rejection == REJECTION
    # What a handler of XmemoryAPIError reads is kept: the status, every detail, and the wait the server asked for.
    assert raised.value.status == status
    assert raised.value.details == {"rejection": REJECTION, "hint": "x"}
    assert raised.value.retry_after == 7


def test_a_refused_write_without_a_rejection_still_raises_write_rejected_error(api, client):
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(400, json=_error("VALIDATION_ERROR", "Exactly one of text or mutations."))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.instance(INSTANCE_ID).write("A teal gadget.")
    error = raised.value
    assert isinstance(error, WriteRejectedError)
    assert error.rejection is None


def test_a_refused_write_whose_rejection_is_no_mapping_has_none_and_keeps_its_details(api, client):
    """``rejection`` is the details' mapping of that name: a list there is no rejection, and the details stay as
    sent."""
    details = {"rejection": ["invalid"], "hint": "x"}
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(400, json=_error("VALIDATION_ERROR", "An invented refusal.", details=details))
    )
    with pytest.raises(WriteRejectedError) as raised:
        client.instance(INSTANCE_ID).write("A teal gadget.")
    assert raised.value.rejection is None
    assert raised.value.details == details


def test_write_async_raises_write_rejected_error_too(api, client):
    api.post(f"/instances/{INSTANCE_ID}/write_async").mock(
        return_value=httpx.Response(400, json=_error("VALIDATION_ERROR", "Refused.", details={"rejection": REJECTION}))
    )
    with pytest.raises(WriteRejectedError) as raised:
        client.instance(INSTANCE_ID).write_async("A teal gadget.")
    assert raised.value.rejection == REJECTION


def test_a_status_poll_for_a_malformed_write_id_raises_what_it_raised_before(api, client):
    """write_status answers ``VALIDATION_ERROR`` for a malformed write id: no write was refused."""
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(
        return_value=httpx.Response(400, json=_error("VALIDATION_ERROR", "Invalid write_id: w-malformed"))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.instance(INSTANCE_ID).write_status("w-malformed")
    assert type(raised.value) is XmemoryAPIError and raised.value.code == "VALIDATION_ERROR"


@pytest.mark.parametrize("status", [400, 200])
async def test_an_async_write_refused_raises_write_rejected_error(api, async_client, status):
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(
            status,
            json=_error("VALIDATION_ERROR", "Refused.", details={"rejection": REJECTION, "hint": "x"}),
            headers={"Retry-After": "7"},
        )
    )
    with pytest.raises(WriteRejectedError) as raised:
        await async_client.instance(INSTANCE_ID).write("A teal gadget.")
    assert raised.value.rejection == REJECTION
    # What a handler of XmemoryAPIError reads is kept, as on the sync path.
    assert raised.value.status == status
    assert raised.value.details == {"rejection": REJECTION, "hint": "x"}
    assert raised.value.retry_after == 7


@pytest.mark.parametrize("status", [400, 200])
async def test_an_async_write_async_refused_raises_write_rejected_error(api, async_client, status):
    api.post(f"/instances/{INSTANCE_ID}/write_async").mock(
        return_value=httpx.Response(
            status, json=_error("VALIDATION_ERROR", "Refused.", details={"rejection": REJECTION})
        )
    )
    with pytest.raises(WriteRejectedError) as raised:
        await async_client.instance(INSTANCE_ID).write_async("A teal gadget.")
    assert raised.value.rejection == REJECTION
    assert raised.value.status == status


@pytest.mark.parametrize("status", [422, 200])
def test_a_lookup_of_an_instance_whose_id_ends_like_a_write_raises_what_it_raised_before(api, client, status):
    """A refusal is a write's by the call made, never by its path: ``GET /instances/write`` looks an instance up."""
    api.get("/instances/write").mock(
        return_value=httpx.Response(status, json=_error("VALIDATION_ERROR", "Invalid instance id: write"))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.admin.get_instance("write")
    assert type(raised.value) is XmemoryAPIError and raised.value.code == "VALIDATION_ERROR"


@pytest.mark.parametrize("status", [422, 200])
async def test_an_async_lookup_of_an_instance_whose_id_ends_like_a_write_raises_what_it_raised_before(
    api, async_client, status
):
    api.get("/instances/write_async").mock(
        return_value=httpx.Response(status, json=_error("VALIDATION_ERROR", "Invalid instance id: write_async"))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        await async_client.admin.get_instance("write_async")
    assert type(raised.value) is XmemoryAPIError


def test_a_write_failing_with_another_code_raises_what_it_raised_before(api, client):
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(429, json=_error("QUOTA_EXCEEDED", "Daily quota exhausted."))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.instance(INSTANCE_ID).write("A teal gadget.")
    assert type(raised.value) is XmemoryAPIError and raised.value.code == "QUOTA_EXCEEDED"


def test_a_validation_error_on_a_call_that_is_no_write_raises_what_it_raised_before(api, client):
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(400, json=_error("VALIDATION_ERROR", "The schema has no objects."))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.admin.create_instance(CLUSTER_ID, "inst", "objects: {}", SchemaType.YML)
    assert type(raised.value) is XmemoryAPIError and raised.value.code == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# Warnings on write results
# ---------------------------------------------------------------------------


NOTES = [{"code": "NOTE", "message": "An invented note.", "field": "text"}]


@pytest.mark.parametrize("call", ["write", "write_async"])
@pytest.mark.parametrize("sent", [NOTES, None], ids=["sent", "absent"])
def test_a_write_result_carries_the_responses_warnings_or_none(api, client, call, sent):
    body = {**_ok([{"write_id": "w-1"}]), **({"warnings": sent} if sent is not None else {})}
    api.post(f"/instances/{INSTANCE_ID}/{call}").mock(return_value=httpx.Response(200, json=body))
    result = getattr(client.instance(INSTANCE_ID), call)("A teal gadget.")
    assert result.warnings == (sent or [])


@pytest.mark.parametrize("call", ["write", "write_async"])
async def test_an_async_clients_write_result_carries_the_responses_warnings(api, async_client, call):
    body = {**_ok([{"write_id": "w-1"}]), "warnings": NOTES}
    api.post(f"/instances/{INSTANCE_ID}/{call}").mock(return_value=httpx.Response(200, json=body))
    assert (await getattr(async_client.instance(INSTANCE_ID), call)("A teal gadget.")).warnings == NOTES


def test_an_items_own_warnings_win_over_the_envelopes(api, client):
    own = [{"code": "OWN", "message": "The item's own note."}]
    body = {**_ok([{"write_id": "w-1", "warnings": own}]), "warnings": NOTES}
    api.post(f"/instances/{INSTANCE_ID}/write").mock(return_value=httpx.Response(200, json=body))
    assert client.instance(INSTANCE_ID).write("A teal gadget.").warnings == own


def test_an_items_own_empty_warnings_win_over_the_envelopes(api, client):
    """An item that says it has no warnings has none, whatever the envelope carries."""
    body = {**_ok([{"write_id": "w-1", "warnings": []}]), "warnings": NOTES}
    api.post(f"/instances/{INSTANCE_ID}/write").mock(return_value=httpx.Response(200, json=body))
    assert client.instance(INSTANCE_ID).write("A teal gadget.").warnings == []


def test_a_dry_runs_own_warnings_stay_its_migrations_and_the_servers_notes_go_to_schema_notices(api, client):
    """A dry run's own ``warnings`` stay its migration's: the server's notes on the schema go to ``schema_notices``."""
    body = {**_ok([{"instance_id": INSTANCE_ID, "current_version": 1}]), "warnings": NOTES}
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(return_value=httpx.Response(200, json=body))
    with pytest.warns(XmemorySchemaNotice):
        planned = client.admin.dry_run_migration(INSTANCE_ID, "objects: {}", SchemaType.YML)
    assert (planned.warnings, planned.schema_notices) == ([], NOTES)


def test_a_call_that_sends_no_schema_leaves_the_responses_warnings_out_of_its_result(api, client):
    body = {**_ok([{"id": INSTANCE_ID, "cluster_id": str(uuid.uuid4()), "name": "inst"}]), "warnings": NOTES}
    api.get(f"/instances/{INSTANCE_ID}").mock(return_value=httpx.Response(200, json=body))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        info = client.admin.get_instance(INSTANCE_ID)
    assert info.schema_notices == [] and not [w for w in caught if issubclass(w.category, XmemorySchemaNotice)]


@pytest.mark.parametrize("sent", [NOTES, None], ids=["sent", "absent"])
def test_write_status_carries_the_servers_warnings_or_none(api, client, sent):
    item = {"write_id": "w-1", "write_status": "completed", **({"warnings": sent} if sent is not None else {})}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    assert client.instance(INSTANCE_ID).write_status("w-1").warnings == (sent or [])


async def test_an_async_status_poll_leaves_the_responses_warnings_out_of_its_result(api, async_client):
    """The response's warnings are a write's alone: a status poll's result carries the status's own, none here."""
    item = {"write_id": "w-1", "write_status": "completed"}
    body = {**_ok([item]), "warnings": NOTES}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=body))
    assert (await async_client.instance(INSTANCE_ID).write_status("w-1")).warnings == []


# ---------------------------------------------------------------------------
# A failed write, as write_status reports it
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("details", [{"rejection": REJECTION}, None], ids=["with rejection", "without"])
def test_a_failed_status_carries_the_writes_error_and_its_rejection_when_sent(api, client, details):
    error = {"code": "VALIDATION_ERROR", "message": "An invented refusal.", **({"details": details} if details else {})}
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented refusal.", "error": error}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.write_status.value == "failed" and status.error_detail == "An invented refusal."
    assert status.error is not None
    assert (status.error.code, status.error.message) == ("VALIDATION_ERROR", "An invented refusal.")
    assert status.error.rejection == (REJECTION if details else None)


def test_a_failed_status_keeps_its_errors_details_beside_its_rejection(api, client):
    """A quota failure's kind, monthly or daily, is in the error's details, which the status keeps."""
    error = {"code": "QUOTA_EXCEEDED", "message": "An invented quota.", "details": {"kind": "monthly_quota_exceeded"}}
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented quota.", "error": error}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.error is not None
    assert status.error.details == {"kind": "monthly_quota_exceeded"} and status.error.rejection is None


def test_a_failed_status_takes_its_rejection_from_details_alone(api, client):
    """``rejection`` is the status's own field, filled from ``details.rejection``: one of that name the error carries
    itself, a list here, is no rejection and does not stop the status from being read."""
    error = {"code": "VALIDATION_ERROR", "message": "An invented refusal.", "rejection": ["invalid"]}
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented refusal.", "error": error}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.error is not None and status.error.rejection is None


def test_a_failed_status_takes_details_rejection_over_a_mapping_of_that_name_beside_it(api, client):
    """Both hold a mapping: the one in ``details`` is the rejection, whatever the error carries itself."""
    beside = {"summary": "Another invented summary.", "entries": []}
    error = {"code": "VALIDATION_ERROR", "message": "An invented refusal.", "rejection": beside}
    error["details"] = {"rejection": REJECTION}
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented refusal.", "error": error}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.error is not None and status.error.rejection == REJECTION


def test_a_failed_status_with_a_null_error_has_no_error_and_keeps_its_detail(api, client):
    """A failed status whose ``error`` is null gives ``error`` None, and ``error_detail`` still says why."""
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented failure.", "error": None}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.error is None and status.error_detail == "An invented failure."


def test_a_failed_status_whose_details_rejection_is_no_mapping_has_none_and_keeps_its_details(api, client):
    """``details.rejection`` that is a list is no rejection: ``rejection`` is ``None``, and the details and
    ``error_detail`` stay as sent."""
    details = {"rejection": ["invalid"], "hint": "x"}
    error = {"code": "VALIDATION_ERROR", "message": "An invented refusal.", "details": details}
    item = {"write_id": "w-1", "write_status": "failed", "error_detail": "An invented refusal.", "error": error}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    status = client.instance(INSTANCE_ID).write_status("w-1")
    assert status.error is not None and status.error.rejection is None
    assert status.error.details == details and status.error_detail == "An invented refusal."


def test_a_completed_status_has_no_error(api, client):
    item = {"write_id": "w-1", "write_status": "completed"}
    api.post(f"/instances/{INSTANCE_ID}/write_status").mock(return_value=httpx.Response(200, json=_ok([item])))
    assert client.instance(INSTANCE_ID).write_status("w-1").error is None
