# Changelog

All notable changes to `xmemory-ai` are documented here.

## 2.2.0

### Changed

- `ReadScope` and `WriteScope` warn with a `FutureWarning` that names a key they
  do not define, whether built directly or given as a `scope=` mapping of any
  kind, and the warning points at the caller's line. 2.1.0 dropped such a key
  without a word, so a misspelt setting, such as `relation_scope="any_end"`, ran
  the call with the default. The key is still dropped and the call runs as
  before, except where warnings are turned into errors (`-W error`, or pytest's
  `filterwarnings = error`): there the call raises and sends nothing. A future
  major release will refuse such a key.
- Docs: the README and the `write` docstrings say that the `on_delete` of the
  role the deleted record holds in each link decides what happens to that link:
  `cascade` removes it, and `nullify` clears only the deleted record's end of
  it, so a link of three or more records keeps its other ends. Either way, the
  deleted record is no longer linked to any of them. A role without one reads as
  `nullify`.

## 2.1.0

### Added

- `WriteScope.relations_scope` decides which links a scoped write may add,
  change, move or remove. `"all_ends"` (the default) allows it only when every record a
  link joins is in the scope or created by the write. `"any_end"` needs one such record, so a
  scoped record can be linked to, unlinked from or moved off a record outside
  the scope. Exported type: `WriteRelationsScope`.
- The default is left out of the request, so a write that keeps it reaches an
  older server unchanged; `"any_end"` needs a server that knows the setting.

### Changed

- `WriteScope` accepts only `"all_ends"` or `"any_end"` for `relations_scope`
  and refuses any other value with a validation error. 2.0.2 dropped whatever
  `relations_scope` it was given, such as a read scope's `"all_relations"`, so a
  write whose scope carried such a value, for example a scope shared with a
  read, ran on 2.0.2 and is refused from 2.1.0. Leave the setting out, or use
  `"all_ends"` or `"any_end"`.

## 2.0.2

### Changed

- Docs: the `RelationCreate`, `RelationUpdate` and `RelationDelete` docstrings
  and the README say how `key` names one of several links between the same
  records on a relation with a key that names its own fields, and that a
  `create` of a key such a link already holds is refused.

## 2.0.1

Docs: a relation's own fields are set by text writes too.

### Changed

- The README's "Fields on a relation" says text writes set a relation's own
  fields too, and that such a field may be `required`; `AddRelation`'s docstring
  no longer says none of its `fields` may be `required`.
- It also says that from text a link's number field takes only a number the
  text writes in digits, so a number with a percent, per mille or per ten
  thousand sign, a scale word, spaced digit groups, words, or a value a
  description computes goes in a relation mutation; and that a declared default
  does not give a new link a required field's value. The error-handling section
  scopes taking a default to an object's field.

## 2.0.0

Every key field required: the notes a schema change gets, and the schema refused
for an object with no key. A major release: text passed as `SchemaType.JSON` is
refused before any request, as the server refuses JSON Schema.

### Added

- `SchemaRejectedError`, a subclass of `XmemoryAPIError`, raised by
  `create_instance`, `update_instance_schema` and `dry_run_migration` when the
  server refuses the schema and names the problem; `.schema_code` holds the
  server's code, as `SCHEMA_ERROR_OBJECT_PRIMARY_KEY_EMPTY` for an object with no
  primary key.
- `schema_notices` on the results of `update_instance_schema` and
  `dry_run_migration`: the notes the server attached to the schema, as sent.
  Each note of those calls and of `create_instance` is also raised as an
  `XmemorySchemaNotice` (a `UserWarning`), as `KEY_FIELDS_MADE_REQUIRED` when a
  key field the schema left optional is stored as required, with what the call
  returned in `.result` and every note of the call in `.schema_notices`, so a
  warnings filter that raises the first loses none of the rest. The server's
  note that JSON Schema input is deprecated
  is kept in `schema_notices` but not raised: the call has already emitted a
  `DeprecationWarning`.

### Changed

- `create_instance`, `update_instance_schema` and `dry_run_migration`, on the
  admin API and its async twin, raise each note the server attaches to the
  schema as an `XmemorySchemaNotice`, where they left the notes out before, but
  for its note that JSON Schema input is deprecated, which the call's own
  `DeprecationWarning` covers. A warnings filter that turns warnings into errors
  raises it from these calls.
- A schema the server refuses and names the problem of raises
  `SchemaRejectedError` where it raised a plain `XmemoryAPIError`; code that
  catches `XmemoryAPIError` still catches it.
- **Breaking:** text passed as `SchemaType.JSON` raises `ValueError` before any
  request, since the server no longer accepts JSON Schema; it was sent as JSON
  Schema with a `DeprecationWarning`. The message says to pass an XMD schema
  instead, and how to convert a JSON Schema:
  `xmemcli xmd convert <file> --key TYPE=FIELD` (xmemcli 3.0.0 or later),
  stating each object type's key. JSON with no type that is no XMD schema is
  still sent as JSON Schema, and the server refuses it with the same advice.

## 1.1.0

An optional schema type that sends XMD written as JSON as XMD, and typed write
refusals.

### Added

- `WriteRejectedError`, a subclass of `XmemoryAPIError`, raised by `write` and
  `write_async` (and their async twins) when the server answers with
  `VALIDATION_ERROR`. Its `rejection` holds the server's
  structured details of the refused write when the response carries them, as a
  plain dict, and is `None` otherwise.
- `warnings` on `WriteResult`, `AsyncWriteResult` and `WriteStatusResult`: the
  notes the server attached to the write, empty when it sent none. A write
  result takes its item's own `warnings` when the item has that key and the
  response's otherwise; a status takes its status item's.
- `WriteStatusResult.error`, a `WriteError`: a failed write's `code`,
  `message` and `details`, and in `rejection` the server's details of a refused
  write when it sends them.
  `None` while the write has not failed; `error_detail` is unchanged.
- The schema type of `create_instance`, `update_instance_schema` and
  `dry_run_migration` is optional. With no type, an XMD schema written as JSON
  is sent as XMD, as the decoded mapping, so every value reaches the schema as
  JSON gave it: a JSON object whose every top-level key is one an XMD schema
  has (`xmd_version`, `title`, `description`, `objects`, `relations`), whose
  `objects` is a nonempty mapping, which nests no more than 64 mappings and
  lists deep (the top level counting as one), and which has an `xmd_version`
  key (whatever the values of `objects`), `objects` whose values are all
  mappings with at least one of them carrying `fields`, or both `objects` and
  `relations` given as mappings, every value of `objects` a mapping. Such a
  schema whose names or strings hold an unpaired UTF-16 surrogate, as a
  character or escaped, raises `ValueError` before any request, since it is
  not valid text. Other JSON with no type, nested more than 64 mappings and
  lists deep (the top level counting as one) or too deeply to decode and JSON
  holding a value it cannot carry back (a number past a float's range, or an
  integer with more digits than the interpreter converts) among it, is sent as
  JSON Schema with the deprecation warning; text that is no JSON, a bare
  `NaN`, `Infinity` or `-Infinity` (which JSON forbids) making it so, is sent
  as `SchemaType.YML` sends it. Text passed as `SchemaType.JSON` or
  `SchemaType.YML` is sent as before.

### Deprecated

- JSON Schema input: text passed as `SchemaType.JSON`, and JSON with no type
  that is no XMD schema, is still sent as JSON Schema, and the call emits a
  `DeprecationWarning`. Send an XMD schema (`SchemaType.YML`, or XMD written as
  JSON with no type) instead.

## 1.0.0

The instance API no longer has an extract-only call. **Breaking:** `extract`
and `ExtractResult` are removed.

### Removed

- `extract`, on the instance API and its async twin, and its result type
  `ExtractResult`. A text write extracts and stores in one call. To check a
  schema, run the XMD validator (`xmemcli xmd validate <schema-file>`); the
  API's errors name what it does not accept.

### Changed

- `describe()` leaves out the extract tool a server may still list, so
  `as_text()`, `as_anthropic_tools()` and `as_openai_tools()` offer only calls
  this client has.

## 0.28.3

The values a write could not store as given name one more reason.

### Changed

- `unstored_field_values` documents the reason `"not_an_allowed_value"`: a value
  given for a field with allowed values that names none of them, which the
  write does not store, so the field keeps what it held. In a field outside the
  key, and in a rename's new key, a value that names one of them in another
  case, accents or surrounding spaces is stored as that value and is not listed. The README and the `changes` docs say so, and the README
  notes that a structured write giving such a value fails, raising
  `XmemoryAPIError` with code `"VALIDATION_ERROR"` naming the allowed values; no
  code changed.

## 0.28.2

Writes and extracts no longer send `extraction_logic`.

### Changed

- `write`, `write_async` and `extract`, on the instance API and its async twin,
  no longer send `extraction_logic`: the server runs every write and extract the
  same way, whatever the field says, and will later stop accepting it. The
  methods still accept `extraction_logic` and ignore it, printing an
  orange-colored deprecation notice to stderr when it is passed; leave it out.
  `ExtractionLogic` stays importable.
- The README no longer documents `extraction_logic`.

## 0.28.1

The write methods show editors and type checkers the arguments they document.

### Changed

- `write` and `write_async`, on the instance API and its async twin, each
  show two signatures: a structured write given `structured_mutations`, and
  one that takes either form, as the method does. A call made with the
  documented arguments type-checks as before, a callback typed to take both
  forms still takes each method, and each call sends the request it sent
  before. Calls that pass an argument these signatures no longer list still
  run, but a type checker now reports them.

## 0.28.0

Agent installation instructions, and the values a write could not store as given.

### Added

- `InstanceInfo.agent_installation_instructions` and
  `agent_installation_instructions_epoch`: guidance the instance's editors add to
  the setup prompt a person pastes into an agent (`None` when there is none), and
  which edit of it the response describes. Both default when the server doesn't
  send them.
- `update_instance_metadata` and `patch_instance_metadata` take
  `agent_installation_instructions` and
  `expected_installation_instructions_epoch`, on the admin API and its async
  twin. Each is sent only when named; `None` clears the value.
- `patch_instance_metadata` takes `expected_owner_instructions_epoch` too: a
  partial update of the standing instructions can now be guarded against a
  concurrent edit, as `update_instance_metadata` always could.

### Changed

- The docs no longer say a partial update can't carry the instructions' epoch
  guard: the API accepts it there, and `patch_instance_metadata` now sends it.
- `WriteResult.changes` and `WriteStatusResult.changes` document
  `unstored_field_values`: each value a write could not store as given in its
  field, with the record, the field, a `reason`, the value `given` and the value
  `stored`. The README shows how to read it.

## 0.27.0

Names a record of a type without a primary key in structured writes.

### Added

- `ObjectUpdate.match` and `allow_bulk`, `ObjectDelete.match` and `allow_bulk`,
  and `RelationEndpoint.match`: for a type declared with `primary_key: []`,
  `match` names the record by field values it holds, compared as keys are, in
  place of `key`. It must single out one record unless `allow_bulk=True`, which
  acts on every record it matches, up to 100 records per request. Each key is
  left out of the request while unset, so a keyed mutation is sent as before.
- `ObjectUpdate` and `ObjectDelete` refuse, with a `ValueError` when built, a
  record named by both `key` and `match`, and `allow_bulk` without `match`.

### Changed

- The README shows an update and a delete by `match`, and says how a record of
  such a type is created: an empty `key` and at least one non-null value.
- `ObjectCreate`'s docstring says the same.

## 0.26.0

Migration plans keep a field's format and the labels on fields and objects.

### Added

- `FieldSpec.format` and `field_kind`, `AddField.format` and `field_kind`,
  `ChangeField.new_format`, `clear_format` and `new_field_kind`,
  `AddObject.interval` and `ChangeObject.new_interval`: the keys a migration
  plan the server returns may carry for a field's declared format and for the
  labels on fields and objects. A plan now keeps them when it is parsed and
  sends them back on `update_instance_schema` and `dry_run_migration`. Before,
  they were dropped at parse, so the plan sent back lacked them; one whose only
  change to a field was its format or label was refused. Each key is left out
  of the request while unset.
- `AddRelation`'s docstring says a relation's field declares no format.

### Changed

- The README's "Schema format" says what the labels on fields and objects are:
  hints xmemory sets, kept when you state one that fits, with a link to the XMD
  guide for what each value means.
- "Fields on a relation" says such a field takes no `format` either, and that a
  field that is not well formed gets its own validation error. The relation
  example says it continues the one above it.

## 0.25.0

Supports a relation's own fields in migration plans.

### Added

- `AddRelation.fields` — the relation's own fields, as a list of `FieldSpec`:
  values that belong to one link, such as a person's title at a company. A
  migration plan the server returns now keeps them when it is parsed
  (`parse_migration_op`, `parse_migration_plan`, `EnhanceSchemaResult`) and
  sends them back on `update_instance_schema` and `dry_run_migration`; before,
  they were dropped at parse. An `AddRelation` without fields serializes as
  before, with no `fields` key.

### Changed

- The README's "Schema format" gains "Fields on a relation": how a relation
  declares them, what such a field may not be, and that they are set when the
  relation is added. The structured write example sets one with a relation
  `create`, and changes it with an `update` in a later write. The schema
  example's objects declare their primary key, which addressing them by `key`
  needs. `FieldSpec`'s docstring says it describes a relation's field too.
- The structured mutation docstrings (`RelationEndpoint`, `ObjectCreate`,
  `ObjectUpdate`, `ObjectDelete`, `RelationUpdate`, `RelationDelete`) name an
  object by its primary-key fields and a link by its endpoints.

## 0.24.4

Documentation-only release: the write docs describe merges and drop mode as
they apply to every text write. No API or behavior change.

### Changed

- The README, the `write` and `write_async` docstrings (sync and async clients)
  and `WriteScope` describe merges and drop mode for every text write.

## 0.24.3

Documentation-only release: corrects the list of schema field types and the name
of the permission related types need. No API or behavior change.

### Changed

- The permission a read with `include_related_types=RelatedTypesMode.TYPES`
  needs is named `instance.get`, as the server now calls it (it was
  `instance.get_own`), in the README, the `read` docstrings and
  `RelatedTypesMode`.

- The README's "Schema format" section lists the field types the server
  accepts: `str`, `int`, `float` and `bool`, with `string`, `integer` and
  `boolean` accepted as aliases. It no longer lists `date` or `datetime`, which
  are not field types: store dates and times in a `str` field, and say in its
  description how they are written.

## 0.24.2

Documentation-only release: describes what a delete reports. No API or behavior
change.

### Changed

- The README gains "What a delete reports": deleting a record never deletes the
  records linked to it; its links are listed under `changes["deleted"]["relations"]`
  (a link the same write also states may be reported under
  `relationship_outcomes` as well, or instead), and a record left with no link
  of a relation under
  `changes["orphaned_records"]`, one entry per record and relation, with
  `object_type_name`, `identity` and `relation`. Advisory, and omitted when there
  is none and by a server that predates the report, so a missing key means none
  reported. Past 100 of one type and relation, the rest arrive folded into one
  entry with a `count`.
- The `write` docstrings (sync and async clients) and the `WriteResult.changes`
  comment describe the same.

## 0.24.1

Documentation-only release: describes mergeable text fields. No API or behavior
change.

### Changed

- The README's "Schema format" section gains "Mergeable text fields": a `str`
  field may declare a `merge` (`rules` and a required `max_length`), so a later
  text write merges its value into the stored text instead of replacing it.
- The `write` docstrings (sync and async clients) and the `WriteResult.changes`
  comment describe `changes["merge_contradictions"]`: one entry per
  contradiction a merge reported for a field the write changed, with
  `object_type_name`, `identity`, `field`, `stored`, `new` and `kept`. Advisory,
  and omitted when there is none; an absent key does not prove the texts agreed.

## 0.24.0

Enhances an instance's schema on the instance's own route.

### Added

- `admin.enhance_instance_schema(instance_id, schema_description,
  current_yml_schema)` on `XmemoryClient` and `AsyncXmemoryClient` — evolves an
  instance's schema and returns the new schema and a migration plan, like
  `enhance_schema`, but on the model the instance is configured to use. It
  calls `POST /instances/{instance_id}/schema/enhance`, with the same body,
  result and `instance.generate_schema` permission as `enhance_schema`.
  `enhance_schema(cluster_id, …)` stays for a schema not tied to an instance,
  on the cluster's model. The README's direct migration flow and
  `examples/direct_rename.py` now use the instance's route.

## 0.23.0

Tells a read the server could not answer as asked apart from one that matched
nothing.

### Added

- `ReadResult.notice` and `TaggedReaderResult.notice` — set when the server could
  not run a query that answers the question as asked, so the empty result beside
  it does not mean nothing is stored; rephrase the question instead of treating
  the data as absent. On a composite read the top level carries it when any
  sub-query was affected, and that sub-query carries it too. `None` on every
  other read, and on a response from a server that predates it.

## 0.22.1

Documentation-only release: describes the order in which writes are applied. No
API or behavior change.

### Changed

- The README gains a "Write ordering" section, and the `write` / `write_async`
  docstrings (sync and async clients) say the same: every write to an instance
  — `write` and `write_async`, text and `structured_mutations` — joins one
  queue. Queued writes are processed in parallel but applied one at a time, in
  the order they were queued, so a sync `write` never jumps ahead of an async
  write queued before it. The order is the order the server receives the
  writes.

## 0.22.0

Says which suggestions can be applied together, and keeps the structured code on
every schema-evolution error.

### Added

- `ProposalItem.apply_blocked` — the review endpoint marks each proposal item that
  cannot be applied as proposed, for example a field that another item in the same
  proposal already adds as part of a new object. Accepting such an item fails the
  whole apply, and `rationale` says why; the items not flagged apply together.
  `False` on a response that carries no flag, so an item from a server that
  predates it reads as not flagged.

### Changed

- The README's suggestion-engine flow and `examples/suggestion_engine_flow.py` leave
  blocked items out of the bulk accept.

### Fixed

- A schema-evolution error that arrives on a 2xx response now raises with its
  `code` and `details`. A long-running review, decide or apply call answers 200
  before it finishes, so its error payload can follow a 200; it raised
  `"… returned no items"` with no `code`, which a caller retrying on
  `stale_proposal_version` could not match.

### Notes

The flag is re-derived on every review, so read it from the latest
`review_suggestions()` rather than caching it across reviews.

## 0.21.0

A scoped write can now skip what falls outside its scope instead of failing on
it. Pass `mode="drop"` on the `WriteScope` and a change outside the scope — and
any change that depended on one — is left out and reported under
`changes["skipped_out_of_scope"]`, while the rest of the write applies: the plan
it would have run unscoped, minus those changes, never one it would not have run.
Drop mode also creates only records whose primary key the scope names, and such
a record need not be stored yet — where the default `"reject"` mode requires
every scoped record to exist — so "create or update exactly this record, and
nothing else" is one call. The default is unchanged and the key is sent only
when it is not `"reject"`, so an unscoped or reject-mode write stays
byte-identical for a server that predates the option. Drop mode itself requires
a server that accepts the field.

### Added

- `WriteScope.mode` (`"reject"` by default, `"drop"` to skip and report),
  serialized only when it is not `"reject"`. The `WriteScopeMode` alias is
  exported alongside `WriteScope`.
- `WriteStatusResult.changes` — the same opaque summary `WriteResult.changes`
  carries, which the server has always sent here and this client dropped. It is
  the only way an async write reports what it did, and the only way a drop-mode
  one reports what it skipped. `None` on a response that carries no summary: a
  write that has not completed, or an older server.

### Notes

An entry under `changes["skipped_out_of_scope"]` is `{operation,
object_type_name, identity, fields, count}`, where `operation` is one of
`create`, `update`, `delete`, `merge`, `link` or `unlink` and `count` is how many
records the entry stands for. `identity` renders a primary key (`field='value'`)
only when the scope itself named that record, and is empty otherwise. The key is
omitted when nothing was skipped.

## 0.20.0

A read can follow the relations further than the touched types' own edges. Pass
`related_types_depth=2` (or 3) alongside
`include_related_types=RelatedTypesMode.TYPES` and every entry under
`related_types.objects` carries its `distance` from the touched types and,
between the touched types and the last level, its own `related` edges; the
payload echoes the depth asked for as `depth` and counts what the server's
budgets kept out of the catalog on `omitted_objects`. Left unset, nothing is sent
and the server serves one level in the shape it always had. Requires a server
that accepts the field.

### Added

- `related_types_depth` on both `read()` methods, sent as `related_types_depth`
  only when set.
- `RelatedTypesObjectType.distance` (`None` on a one-level read), `.related` and
  `.omitted_related`; `RelatedTypes.depth` and `.omitted_objects`. A one-level
  read carries none of these keys and they read as their defaults, so an older
  server's payload parses too.

## 0.19.0

The `related_types` catalog of object types is now `objects` (was `types`), so
the two catalogs read as a pair, `objects` and `relations`. `RelatedTypes.objects`
replaces `RelatedTypes.types`; nothing else changes. Requires a server that
serves the renamed key; an older server's payload is rejected as unknown.

## 0.18.0

A read can now say what else the memory could answer about. Pass
`include_related_types=RelatedTypesMode.TYPES` and the result carries
`related_types`: the object types the read touched, each with the fields it did
not return and the object types a declared relation links it to, plus a catalog
that describes every named type and relation once. It is derived from the
instance schema and the statements the read executed, so it costs no extra rows
and no model call, and an agent can phrase a deliberate follow-up read instead
of guessing.

### Added

- `include_related_types` on both `read()` methods, sent as
  `include_related_types` only when set, and `ReadResult.related_types`, `None`
  unless the read asked for it. The `RelatedTypes` model and its parts —
  `RelatedTypesTouched`, `RelatedTypesLink`, `RelatedTypesObjectType`,
  `RelatedTypesRelation` — and the `RelatedTypesMode` and `RelationCardinality`
  enums are exported. A cardinality this release does not know arrives as a
  plain string rather than failing the read.
- `403 FORBIDDEN` joins the read codes: the option needs the `instance.get_own`
  permission on the API key, the same one the schema endpoints need, and the
  server names it in the message.

### Notes

The server caps the payload and says so: `truncated`, `omitted_touched` and each
touched type's `omitted_related` count what was dropped. A server that predates
the option rejects the unknown body field, so only pass `include_related_types`
to a server that carries it; a read that does not pass it is byte-identical to
before.

## 0.17.1

Documentation-only release: states what a read answers with, now that the API
says it the same way for a single question and a composite one. A read gives one
of four answers, and in `raw-tables` / `xresponse` mode the value of
`reader_result` says which: rows; the empty result, exactly
`{"columns": [], "rows": []}` or `{"objects": [], "relations": []}`, when the
query executed and matched nothing; `None` when the schema provably cannot
represent the concept; and no result at all when every sub-query's SQL failed —
that read raises `XmemoryAPIError` with `.status` `422` and `.code`
`INVALID_INPUT` instead of arriving as an empty table or a server error. The
same values appear per sub-query in `reader_results`, where a failed sub-query
carries the empty result with `error` set, so read `error` first.

No API or behavior change: `reader_result` was always a passthrough of whatever
the server sent, and this release pins that with tests and says it in the
docstrings and the README (*What comes back*, and `422 INVALID_INPUT` under
*Read codes*). Against a server without the API change, a read that matched
nothing came back as `None` at the top level and as a column-bearing empty table
under `reader_results`; the shapes above are what a server carrying it sends.

## 0.17.0

Sends an `X-Xmemory-Client` header on every request so the server can attribute traffic to this SDK.

### Added

- Both `XmemoryClient` and `AsyncXmemoryClient` now send
  `X-Xmemory-Client: xmemory-python/0.17.0 (python <version>; <system>-<machine>)` on every request
  they issue, including `check_health()`. It is unconditional and identical on a client you supplied,
  and it is added per request rather than installed on the client, so a client you pass in is never
  modified. The note carries the interpreter version, the OS name and the machine architecture —
  never the hostname — and anything outside letters, digits, `.`, `_` and `-` is dropped from each
  field, falling back to `unknown` when nothing usable is left.
- `xmemory.__version__`, the version the header reports. `pyproject.toml` carries the same literal;
  the two are twins that must be bumped together, and a test fails if they ever
  disagree. It is deliberately not bound by
  `from xmemory import *`, so it cannot overwrite a `__version__` of your own.
- `xmemory.client_identity()`, which returns that same header value, and `xmemory.CLIENT_HEADER`,
  the header name, so you can send it yourself on an HTTP client you build.

Your `User-Agent` is not read and not written, on any client. A dedicated header rather than
`User-Agent` because that field belongs to whoever built the request — you, httpx, or the platform
hosting your code — and a library claiming it has to decide which of them to overrule.

The trade is that an intermediary which strips unknown `X-` headers drops attribution where a
`User-Agent` would have survived. Nothing else changes on the wire, and the request still carries
httpx's own `User-Agent`, so a stripped header is counted as a generic Python HTTP caller rather than
as no caller at all.

### Notes

`check_health()` is unauthenticated, on both paths — it requests `/healthz`, which takes
no API key. Every other request carries the key, whichever client issues it.

## 0.16.0

Adds scoped writes. A write was previously all-or-nothing about what it could
touch: the extractor saw only the text, and whatever it produced was reconciled
against the whole instance — so a note about someone the instance already knows
could just as easily land as a second, near-identical record. A scope names the
records the write is about, which both tells the extractor what to fold the new
information into and confines the result to those records.

### Added

- `scope` on `write` and `write_async` (sync and async clients alike), taking a
  `WriteScope` of concrete existing objects. Their current values are shown to
  the extractor so the write updates them instead of creating duplicates, and
  the write is then confined to the scope: it may only modify or delete the
  scoped objects and create new objects and relations anchored to them. Anything
  else fails the write. The confinement is checked against the resulting plan
  rather than requested of the extractor, so it holds however the extraction
  turned out.
- `WriteScope`, re-exported from `xmemory`. It carries only `objects` — unlike
  `ReadScope` there is no relation policy, because the relations among the
  scoped objects always accompany the hint.
### Notes

A scope names its objects by user-defined primary key, so only types that
declare one can be scoped. That is deliberate: it keeps a scope expressed in the
same identity the rest of your schema uses, rather than in server-generated ids.

Scope applies to text writes only. Combining it with `structured_mutations`
raises a `ValueError` here rather than travelling to the server, because those
bypass extraction and leave a scope nothing to anchor to. Everything else stays
a server-side decision and surfaces as an `XmemoryAPIError` — including the
extraction logic a scope may be used with and the cap on how many objects one
scope may name, both of which are deployment configuration this library should
not be second-guessing or silently working around.

One thing worth knowing before granting it: a scoped write additionally requires
**read** permission on the instance. The scoped records' current field values
ride the extraction prompt, so a scope is not merely a restriction — it is also
a read of those rows, and a write-only caller is refused it.

## 0.15.0

Surfaces the console link the API has always sent with every data operation and this
client dropped.

### Added

- `console_url` on `ReadResult`, `WriteResult`, `AsyncWriteResult`, `WriteStatusResult`
  and `ExtractResult` — the deep link to that operation's trace in the xmemory console.
  `AsyncWriteResult` gains `trace_id` in the same pass: the fire-and-forget path this
  library recommends for writes was the one with no way to point at what it did.

### Notes

The link is per operation, not per record, and it is `None` whenever the server has no
console configured — self-hosting without one is ordinary, so a caller rendering it must
handle its absence rather than assume a link is always there.

Why it matters beyond convenience: the one instruction xmemory ships about how an agent
should talk about recalled data asks it to name the record an answer rests on and link
the read that produced it. Through this library that was not followable without
rebuilding the URL from a trace id and a hostname the caller had to know.

## 0.14.0

Adds the connect instructions for an instance — how to reach the same memory from
another agent surface — which the API, the MCP tools and `xmemcli instance setup`
already served and the SDKs did not.

### Added

- `AdminAPI.get_setup_instructions(instance_id)` and `InstanceAPI.setup_instructions()`,
  with async counterparts. On both because the MCP instance connection serves the same
  tool, so a caller holding an instance handle should not have to reach through `admin`.
- `format=SetupFormat.PROJECT` additionally returns the files a customer commits so a
  whole team gets an instance without each person running the steps by hand. Read
  `AgentSetupResult.format` on the way out: a server older than that parameter ignores
  it and still answers 200, so asking is not the same as receiving.
- New exports: `AgentSetupResult`, `AgentSetupSurface`, `AgentSetupStep`, `ProjectSetup`,
  `ProjectFragment`, `SetupFormat`, `StepKind`, `FragmentMerge`.

### Notes

Nothing returned carries a credential: the steps tell a reader to sign in themselves,
out of band, so an instance id remains an identifier rather than a key.

Advisory values tolerate what this release has not heard of: `AgentSetupSurface.surface`
is a plain string, and `AgentSetupStep.kind`, `ProjectFragment.merge` and `format` accept
an unknown value as a string while still resolving a known one to its enum member. A
strict enum on any of them would turn an additive server change into a validation error
over the whole result, not just that field. A `kind` you do not recognise is not
executable.

## 0.13.0

Surfaces the agent-facing instance metadata the API already returns: what a
memory is *for*, the standing preference set for how agents should use it, and
the advisory hints that seed a connect flow.

Nothing here is required. Older versions keep working against the same server —
they simply do not see these fields.

### Added

- `DescribeResult.purpose`, `.owner_instructions` and `.usage_brief`.
  `as_text()` now includes the first two — the purpose under the instance line,
  the standing preference above the schema summary so a long schema cannot bury
  it. Each is labelled with where it came from rather than as this library's own
  words, because anyone holding edit permission on an instance can set either
  one, so a label naming an author would claim something no response can verify.
  `usage_brief` is exposed as an attribute but deliberately left out of
  `as_text()`, because it restates the schema summary already in there.
- Agent metadata on `InstanceInfo`: `agent_surfaces`,
  `agent_default_binding_tier`, `agent_engagement_hints`,
  `agent_owner_instructions` and `agent_owner_instructions_epoch`. Typed as
  plain strings rather than enums so a value added to the server after this
  release is read rather than rejected.
- `admin.patch_instance_metadata(...)` (sync and async) — `PATCH
  /instances/{id}`. Every argument is optional and independent: omit one and the
  stored value is untouched, pass `None` to clear it.
- `AgentSurface` and `BindingTier` enums for the accepted hint values, plus the
  `UNSET` sentinel (and `UnsetType`) that distinguishes "leave it alone" from
  "clear it". Plain strings are accepted wherever an enum is, so a newer server
  can be driven without waiting for a release here.
- `admin.update_instance_metadata(...)` gained `agent_owner_instructions` and
  `expected_owner_instructions_epoch`. Pass the epoch from the response you
  composed your edit from and the server refuses a save that raced someone
  else's rather than overwriting it.

## 0.12.0

Structured writes: `write` and `write_async` now also accept
`structured_mutations` — an ordered list of deterministic, LLM-free
create/update/delete mutations of objects and relations, mutually exclusive
with `text`. Mutations can be built from the new typed models
(`ObjectMutation`, `RelationMutation`, `ObjectCreate/Update/Delete`,
`RelationCreate/Update/Delete`, `RelationEndpoint` — all exported) or passed as
plain dicts in the API's wire form; a `None` value inside a mutation's
`values` clears that field. Plain text writes are unchanged on the wire.

Requires a server with structured-writes support (`structured_mutations` on
`/write` and `/write_async`); older servers reject the new request field.

### Added

- `write(structured_mutations=[...])` / `write_async(structured_mutations=[...])`
  on both the sync and async instance APIs (`text` is now optional; exactly one
  of the two inputs must be provided, enforced client-side with `ValueError`).
- Typed mutation models: `WriteMutation`, `ObjectMutation`, `ObjectCreate`,
  `ObjectUpdate`, `ObjectDelete`, `RelationMutation`, `RelationCreate`,
  `RelationUpdate`, `RelationDelete`, `RelationEndpoint`.

## 0.11.0

Licensing-only release: the client library is now MIT-licensed. Package
metadata changes from `Proprietary` to `MIT`, and a `LICENSE` file ships in the
sdist and wheel. The MIT grant covers this client library only — the xmemory
service and the technology behind it stay proprietary to xmemory Inc., and use
of the service remains governed by its Terms & Conditions. No API or behavior
change.

## 0.10.1

Documentation-only release: removes `402 TRIAL_ENDED` from the documented error
contract. The server no longer emits it — trials were removed end-to-end — so
`402 Payment Required` now means `QUOTA_EXCEEDED` only. No API or behavior
change: `XmemoryAPIError.code` was always a passthrough of whatever the server
sent, so nothing in the client ever special-cased `TRIAL_ENDED`. Callers still
branch on `.code`, not the bare status. (The 0.9.0 note below stands as a record
of the old contract.)

## 0.10.0

Surfaces per-sub-query answers from the reader's question decomposition. When
the server splits a composite query (several independent questions in one
`read`) into sub-queries, the response now carries one answer per sub-query
alongside the existing combined answer. Purely additive — existing callers that
only read `reader_result` are unaffected.

### Added

- `ReadResult.reader_results` — a list of `TaggedReaderResult`, one entry per
  sub-query the server decomposed the query into (a single-intent query yields
  exactly one entry). `reader_result` stays the combined back-compat value (for
  `single-answer` mode, a labelled multi-part string). The list is empty against
  a server without question decomposition, or when it is disabled.
- `TaggedReaderResult` — carries `sub_query` (the sub-question), `reader_result`
  (its answer, in the requested read mode), and `error` (a user-safe message set
  when that one sub-query could not be answered while the others still were;
  `None` otherwise). Exported from the package root.

## 0.9.0

Surfaces the accounts API's new account/billing and rate-limit error contract.
The client stays status-agnostic, but now carries the discriminating `code`,
the structured `details`, and the `Retry-After` header all the way to callers.

### Added

- `XmemoryAPIError.retry_after` — the HTTP `Retry-After` response header parsed
  to a non-negative `int` number of seconds (delta-seconds form), or `None` when
  the server did not send one (or sent an HTTP-date). A negative delta is clamped
  to `0`, so `time.sleep(e.retry_after or 1)` never raises. Populated for
  resettable `QUOTA_EXCEEDED` (402) and `RATE_LIMITED` (429) responses. The
  library does **not** retry automatically — it only surfaces the value.

### Fixed

- `XmemoryAPIError.details` is now populated for the standard
  `{"errors": [{"code", "message", "details"}]}` envelope. Previously the
  transport dropped `details` for this shape and only propagated it for the
  schema-evolution `{"status": "error", "error_type", ...}` payload. This is how
  the new `402 QUOTA_EXCEEDED` quota metadata —
  `details.kind` (`daily_quota_exceeded` / `monthly_quota_exceeded`) and
  `details.retry_after_seconds` — reaches callers.

### Notes — accounts error contract

`402 Payment Required` now means two different things, discriminated by `code`,
never by the bare status: `QUOTA_EXCEEDED` (plan/usage allowance exhausted,
non-retryable) and `TRIAL_ENDED` (trial over / subscription lapsed,
non-retryable). Genuine velocity limits are now `429 RATE_LIMITED` (retryable
with backoff, honoring `Retry-After`) — quota is no longer a 429. Branch on
`code`, not on HTTP status. See the README "Error handling" section.

## 0.8.0

Replaces the legacy `cleaned_objects` echo on the write response with the new
`changes` summary.

### Added

- `WriteResult.changes` — the `/write` response's summary of what the write did,
  grouped into `created` / `updated` / `deleted`. Exposed as-is; defaults to
  `None` when an older server omits it.

### Removed

- `WriteResult.cleaned_objects` — superseded by `changes`. The server still
  returns the field to direct/SDK callers, but it is no longer parsed or
  exposed. Read `changes` instead.
- `ExtractionLogic.REGULAR` — the server no longer supports the regular
  extraction mode. The enum is now `FAST` and `DEEP`, and `extraction_logic`
  continues to default to `ExtractionLogic.FAST`.

## 0.7.1

### Added

- `DescribeResult.about` — the describe endpoint's first-party-positioning
  string is now parsed and exposed, and surfaced in `as_text()`. Defaults to
  `""` when an older server omits it.

## 0.7.0

Adds **scoped reads**. This release is purely additive — existing `read()`
callers are unchanged.

### Added — instance (`client.instance(id)`)

- `read(...)` accepts an optional `scope=ReadScope(...)` to restrict the read to
  a set of concrete objects. Each object is named by a `ScopeObject(type=...,
  key={...})` identifying it by its user-defined primary key. By default only
  those objects are in scope; set `ReadScope.relations_scope="all_relations"` to
  also expose the relations among them.

### Added — DTOs (re-exported from `xmemory`)

- `ReadScope` and `ScopeObject`.

## 0.6.1

### Fixed

- `WriteQueueStatus` now includes the two-phase write-pipeline statuses
  `extracting`, `extracted`, and `applying`. Previously, polling
  `write_status` against a server running the parallel-extraction pipeline
  raised a Pydantic `ValidationError` on these values. They are non-terminal
  (in-progress) states — keep polling until `completed` / `failed`.

## 0.6.0

Adds the **schema-evolution** surface. This release is purely additive —
existing methods are unchanged and older callers keep working.

### Added — admin (`client.admin`)

- `enhance_schema(cluster_id, schema_description, current_yml_schema)` → `EnhanceSchemaResult`.
  Evolves an existing schema and returns an executor-ready `migration_plan`.
- `dry_run_migration(instance_id, schema_text, schema_type, *, migration_plan, confirm_destructive)`
  → `DryRunResult`. Previews the planned DDL without applying it.
- `list_migrations(instance_id, *, limit, before_id, include_yaml)` → `ListMigrationsResult`.
- `get_migration(instance_id, migration_id, *, include_yaml)` → `MigrationRecord`.

### Added — instance (`client.instance(id)`)

- `review_suggestions()` → `ReviewSuggestionsResult` (the rolling consolidated proposal).
- `decide_suggestions(proposal_version, decisions)` → `DecideSuggestionsResult`.
- `apply_pending_decisions(proposal_version)` → `ApplyPendingDecisionsResult`.

### Changed (backwards-compatible)

- `update_instance_schema(...)` accepts optional `migration_plan` and
  `confirm_destructive`. Calls without them keep the legacy additive-only
  behaviour. The returned `InstanceInfo` now also carries `migration_id`,
  `prior_version`, `new_version`, and `migration_warnings` when a migration ran.
- `XmemoryAPIError` gained `.code` (structured error code, e.g.
  `stale_proposal_version`) and `.details`. Existing `.status` usage is
  unchanged.

### Added — DTOs (re-exported from `xmemory`)

- Migration ops: `MigrationPlan`, `MigrationOp`, `FieldSpec`, `AddObject`,
  `RemoveObject`, `RenameObject`, `ChangeObject`, `AddField`, `RemoveField`,
  `RenameField`, `ChangeField`, `AddRelation`, `RemoveRelation`,
  `RenameRelation`, `ChangeRelation`, plus `parse_migration_op` /
  `parse_migration_plan` helpers.
- Results: `EnhanceSchemaResult`, `DryRunResult`, `PlanSummary`,
  `MigrationRecord`, `ListMigrationsResult`, `ConsolidatedProposal`,
  `ProposalItem`, `ReviewSuggestionsResult`, `DecisionInput`,
  `RecordedDecision`, `DependencyWarning`, `DecideSuggestionsResult`,
  `ApplyPendingDecisionsResult`.

See `examples/suggestion_engine_flow.py` and `examples/direct_rename.py`, and
the [Python guide](https://xmemory.ai/python/) /
[API reference](https://xmemory.ai/api/#schema-evolution).