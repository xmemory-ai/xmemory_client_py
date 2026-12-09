"""What a schema change hands back: the server's notes, and the schema it refuses.

A create, a schema update and a dry run keep the notes the server attached to the schema they sent, as it sent them, in
``schema_notices`` where the call returns a result, and raise each as an ``XmemorySchemaNotice``, so a create, which
returns an instance handle, loses none; ``KEY_FIELDS_MADE_REQUIRED`` says a key field the schema left optional is stored
required. A schema the server refuses and names the problem of, in either error shape and on a 2xx too, raises
``SchemaRejectedError``, an ``XmemoryAPIError``, with the server's code in ``schema_code``, as
``SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY`` for an object with no primary key. Every other failure raises what it raised
before.
"""

import pickle
import uuid
import warnings
from multiprocessing.reduction import ForkingPickler

import httpx
import pytest
import respx

from xmemory import (
    KEY_FIELDS_MADE_REQUIRED,
    SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY,
    AsyncXmemoryClient,
    SchemaRejectedError,
    SchemaType,
    WriteRejectedError,
    XmemoryAPIError,
    XmemoryClient,
    XmemorySchemaNotice,
)

CLUSTER_ID = str(uuid.uuid4())
INSTANCE_ID = str(uuid.uuid4())
BASE_URL = "https://api.xmemory.ai"
SCHEMA = "objects:\n  Gadget:\n    fields:\n      label: {type: str}\n    primary_key: [label]\n"
NOTE = {
    "code": KEY_FIELDS_MADE_REQUIRED,
    "message": "Every key field is required, so the key fields of object 'Gadget' the schema left unrequired "
    "('label') are stored as required.",
    "field": "objects.Gadget.primary_key",
}
INSTANCE = {"id": INSTANCE_ID, "cluster_id": CLUSTER_ID, "name": "inst"}
DRY_RUN = {"instance_id": INSTANCE_ID, "current_version": 3, "statements": [], "warnings": ["a migration note"]}
KEYLESS = {
    "error_code": SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY,
    "field_path": "objects.Gadget.primary_key",
}


def _ok(item: dict, notes: list[dict] | None = None) -> dict:
    return {"ids": [str(uuid.uuid4())], "items": [item], "errors": [], **({"warnings": notes} if notes else {})}


@pytest.fixture(autouse=True)
def api():
    with respx.mock(base_url=BASE_URL) as mock:
        yield mock


@pytest.fixture()
def client():
    with XmemoryClient(url=BASE_URL, api_key="test-api-key") as c:
        yield c


@pytest.fixture()
async def async_client():
    async with AsyncXmemoryClient(url=BASE_URL, api_key="test-api-key") as c:
        yield c


def _notices(caught: list[warnings.WarningMessage]) -> list[XmemorySchemaNotice]:
    return [w.message for w in caught if isinstance(w.message, XmemorySchemaNotice)]


def test_a_create_raises_each_note_as_a_notice(api, client):
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE])))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        created = client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    assert created.id == INSTANCE_ID
    [notice] = _notices(caught)
    assert (str(notice), notice.code, notice.field) == (NOTE["message"], NOTE["code"], NOTE["field"])
    assert caught[0].filename == __file__


def test_an_update_keeps_its_notes_and_raises_them(api, client):
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [NOTE])))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        updated = client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert updated.schema_notices == [NOTE]
    assert [n.code for n in _notices(caught)] == [KEY_FIELDS_MADE_REQUIRED]


def test_a_dry_run_keeps_its_notes_beside_its_own_warnings(api, client):
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [NOTE]))
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        planned = client.admin.dry_run_migration(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert (planned.schema_notices, planned.warnings) == ([NOTE], ["a migration note"])
    assert len(_notices(caught)) == 1


def test_a_change_with_no_notes_raises_none(api, client):
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE)))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        updated = client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert updated.schema_notices == [] and _notices(caught) == []


async def test_an_async_create_update_and_dry_run_raise_their_notes_too(api, async_client):
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE])))
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [NOTE])))
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [NOTE]))
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        await async_client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
        updated = await async_client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
        planned = await async_client.admin.dry_run_migration(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert updated.schema_notices == [NOTE]
    assert (planned.schema_notices, planned.warnings) == ([NOTE], ["a migration note"])
    assert [n.code for n in _notices(caught)] == [KEY_FIELDS_MADE_REQUIRED] * 3


def test_a_notice_a_warnings_filter_raises_carries_what_the_call_returned(api, client):
    """The change is made when the notice is raised, so a caller whose filter turns it into an error loses nothing."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE])))
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [NOTE])))
    with warnings.catch_warnings():
        warnings.simplefilter("error", XmemorySchemaNotice)
        with pytest.raises(XmemorySchemaNotice) as created:
            client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
        with pytest.raises(XmemorySchemaNotice) as updated:
            client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert created.value.result.id == INSTANCE_ID
    assert updated.value.result.schema_notices == [NOTE]


async def test_an_async_notice_a_warnings_filter_raises_carries_the_instance_handle(api, async_client):
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE])))
    with warnings.catch_warnings():
        warnings.simplefilter("error", XmemorySchemaNotice)
        with pytest.raises(XmemorySchemaNotice) as created:
            await async_client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    assert created.value.result.id == INSTANCE_ID


def test_a_notice_a_warnings_filter_raises_carries_every_note_of_the_call(api, client):
    """A strict filter stops a create at its first note, and a create returns no result to keep the rest, so each notice
    carries the call's notes in ``schema_notices``, the raised one and all after it."""
    other = {**NOTE, "field": "objects.Widget.primary_key"}
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE, other]))
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", XmemorySchemaNotice)
        with pytest.raises(XmemorySchemaNotice) as created:
            client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    assert created.value.field == NOTE["field"]
    assert created.value.schema_notices == [NOTE, other]
    assert pickle.loads(ForkingPickler.dumps(created.value)).schema_notices == [NOTE, other]


def _invalid_input(details: dict) -> dict:
    return {"ids": [], "items": [], "errors": [{"code": "INVALID_INPUT", "message": "No key.", "details": details}]}


def _schema_refusal(details: dict) -> dict:
    return {
        "status": "error",
        "error_type": "invalid_schema_references",
        "error_message": "No key.",
        "details": details,
    }


@pytest.mark.parametrize("status", [422, 200])
def test_a_create_refused_for_an_object_with_no_key_raises_schema_rejected_error(api, client, status):
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(status, json=_invalid_input(KEYLESS))
    )
    with pytest.raises(SchemaRejectedError) as raised:
        client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    assert (raised.value.schema_code, raised.value.code, raised.value.status) == (
        SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY,
        "INVALID_INPUT",
        status,
    )
    assert isinstance(raised.value, XmemoryAPIError) and raised.value.details == KEYLESS


def test_a_notice_a_warnings_filter_raises_on_a_create_survives_pickling_with_the_created_id(api, client):
    """Under a strict filter in a worker process, the notice reaches the parent with the created instance's id, its
    message, code and field, and without the handle, whose client does not cross processes."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(201, json=_ok(INSTANCE, [NOTE])))
    with warnings.catch_warnings():
        warnings.simplefilter("error", XmemorySchemaNotice)
        with pytest.raises(XmemorySchemaNotice) as created:
            client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    rebuilt = pickle.loads(ForkingPickler.dumps(created.value))
    assert type(rebuilt) is XmemorySchemaNotice and str(rebuilt) == str(created.value)
    assert (rebuilt.result_id, rebuilt.code, rebuilt.field, rebuilt.result) == (
        INSTANCE_ID,
        created.value.code,
        created.value.field,
        None,
    )
    assert created.value.result.id == INSTANCE_ID


def test_a_notice_a_warnings_filter_raises_on_an_update_or_dry_run_survives_pickling_with_the_result(api, client):
    """An update's or a dry run's result is plain data, so under a strict filter in a worker process the notice reaches
    the parent with the whole result: the change it made, or the migration it planned."""
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [NOTE])))
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [NOTE]))
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", XmemorySchemaNotice)
        with pytest.raises(XmemorySchemaNotice) as updated:
            client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
        with pytest.raises(XmemorySchemaNotice) as planned:
            client.admin.dry_run_migration(INSTANCE_ID, SCHEMA, SchemaType.YML)
    for raised in (updated, planned):
        rebuilt = pickle.loads(ForkingPickler.dumps(raised.value))
        assert type(rebuilt.result) is type(raised.value.result)
        assert rebuilt.result == raised.value.result
    assert planned.value.result.instance_id == INSTANCE_ID


def test_a_schema_rejected_error_survives_pickling(api, client):
    """A refusal raised in a worker process reaches its parent whole."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(return_value=httpx.Response(422, json=_invalid_input(KEYLESS)))
    with pytest.raises(SchemaRejectedError) as raised:
        client.admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    rebuilt = pickle.loads(pickle.dumps(raised.value))
    assert type(rebuilt) is SchemaRejectedError and str(rebuilt) == str(raised.value)
    assert (rebuilt.schema_code, rebuilt.code, rebuilt.status, rebuilt.details) == (
        SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY,
        "INVALID_INPUT",
        422,
        KEYLESS,
    )


@pytest.mark.parametrize("status", [422, 200])
def test_an_update_or_dry_run_refused_raises_schema_rejected_error(api, client, status):
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(status, json=_schema_refusal(KEYLESS)))
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(status, json=_schema_refusal(KEYLESS))
    )
    with pytest.raises(SchemaRejectedError) as updated:
        client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    with pytest.raises(SchemaRejectedError) as dry_run:
        client.admin.dry_run_migration(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert updated.value.schema_code == dry_run.value.schema_code == SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY
    assert updated.value.code == "invalid_schema_references" and updated.value.status == status


@pytest.mark.parametrize("status", [422, 200])
@pytest.mark.parametrize("call", ["create", "update", "dry_run"])
async def test_an_async_schema_change_refused_raises_schema_rejected_error(api, async_client, call, status):
    admin = async_client.admin
    if call == "create":
        api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
            return_value=httpx.Response(status, json=_invalid_input(KEYLESS))
        )
        sent = admin.create_instance(CLUSTER_ID, "inst", SCHEMA, SchemaType.YML)
    elif call == "update":
        api.put(f"/instances/{INSTANCE_ID}/schema").mock(
            return_value=httpx.Response(status, json=_schema_refusal(KEYLESS))
        )
        sent = admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    else:
        api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
            return_value=httpx.Response(status, json=_schema_refusal(KEYLESS))
        )
        sent = admin.dry_run_migration(INSTANCE_ID, SCHEMA, SchemaType.YML)
    with pytest.raises(SchemaRejectedError) as raised:
        await sent
    assert (raised.value.schema_code, raised.value.status) == (SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY, status)


def test_a_schema_failure_naming_no_schema_problem_raises_what_it_raised_before(api, client):
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(
        return_value=httpx.Response(422, json=_schema_refusal({"apply_error": "x"}))
    )
    with pytest.raises(XmemoryAPIError) as raised:
        client.admin.update_instance_schema(INSTANCE_ID, SCHEMA, SchemaType.YML)
    assert type(raised.value) is XmemoryAPIError


def test_a_call_that_sends_no_schema_raises_what_it_raised_before(api, client):
    """A write still raises `WriteRejectedError`, and another call an `XmemoryAPIError`, whatever its details hold."""
    api.post(f"/instances/{INSTANCE_ID}/write").mock(
        return_value=httpx.Response(
            400,
            json={
                "ids": [],
                "items": [],
                "errors": [{"code": "VALIDATION_ERROR", "message": "No.", "details": KEYLESS}],
            },
        )
    )
    api.get(f"/instances/{INSTANCE_ID}").mock(return_value=httpx.Response(422, json=_invalid_input(KEYLESS)))
    with pytest.raises(WriteRejectedError):
        client.instance(INSTANCE_ID).write("A teal gadget.")
    with pytest.raises(XmemoryAPIError) as read:
        client.admin.get_instance(INSTANCE_ID)
    assert type(read.value) is XmemoryAPIError


JSON_SCHEMA = '{"type": "object", "properties": {"label": {"type": "string"}}}'
DEPRECATED = {
    "code": "JSON_SCHEMA_DEPRECATED",
    "message": "JSON Schema input is deprecated: send an XMD schema instead.",
    "field": "json_schema",
}


def test_the_server_s_json_schema_deprecation_is_kept_but_not_raised_again(api, client):
    """The server notes a JSON Schema submission (sent with no type named) as deprecated, and the SDK already warns with
    a `DeprecationWarning` before sending it: that note stays in ``schema_notices`` and is not raised again as an
    `XmemorySchemaNotice`, so a caller that turns warnings into errors but ignores deprecations gets the instance,
    update or preview it asked for."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(201, json=_ok(INSTANCE, [DEPRECATED]))
    )
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [DEPRECATED])))
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [DEPRECATED]))
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        warnings.simplefilter("ignore", DeprecationWarning)
        created = client.admin.create_instance(CLUSTER_ID, "inst", JSON_SCHEMA)
        updated = client.admin.update_instance_schema(INSTANCE_ID, JSON_SCHEMA)
        planned = client.admin.dry_run_migration(INSTANCE_ID, JSON_SCHEMA)
    assert created.id == INSTANCE_ID
    assert (updated.schema_notices, planned.schema_notices) == ([DEPRECATED], [DEPRECATED])


def test_the_json_schema_deprecation_beside_another_note_skips_only_itself(api, client):
    """The deprecation note is passed over, and the note after it is still raised, by each of the three calls."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(201, json=_ok(INSTANCE, [DEPRECATED, NOTE]))
    )
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(
        return_value=httpx.Response(200, json=_ok(INSTANCE, [DEPRECATED, NOTE]))
    )
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [DEPRECATED, NOTE]))
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.simplefilter("ignore", DeprecationWarning)
        client.admin.create_instance(CLUSTER_ID, "inst", JSON_SCHEMA)
        client.admin.update_instance_schema(INSTANCE_ID, JSON_SCHEMA)
        client.admin.dry_run_migration(INSTANCE_ID, JSON_SCHEMA)
    assert [n.code for n in _notices(caught)] == [KEY_FIELDS_MADE_REQUIRED] * 3


async def test_an_async_json_schema_deprecation_is_kept_but_not_raised_again(api, async_client):
    """The async calls keep the server's deprecation note and do not raise it again, as the sync ones do."""
    api.post(f"/clusters/{CLUSTER_ID}/instances").mock(
        return_value=httpx.Response(201, json=_ok(INSTANCE, [DEPRECATED]))
    )
    api.put(f"/instances/{INSTANCE_ID}/schema").mock(return_value=httpx.Response(200, json=_ok(INSTANCE, [DEPRECATED])))
    api.post(f"/instances/{INSTANCE_ID}/migrations/dry_run").mock(
        return_value=httpx.Response(200, json=_ok(DRY_RUN, [DEPRECATED]))
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        warnings.simplefilter("ignore", DeprecationWarning)
        created = await async_client.admin.create_instance(CLUSTER_ID, "inst", JSON_SCHEMA)
        updated = await async_client.admin.update_instance_schema(INSTANCE_ID, JSON_SCHEMA)
        planned = await async_client.admin.dry_run_migration(INSTANCE_ID, JSON_SCHEMA)
    assert created.id == INSTANCE_ID
    assert (updated.schema_notices, planned.schema_notices) == ([DEPRECATED], [DEPRECATED])
