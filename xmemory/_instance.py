import threading
import time
from datetime import date, datetime
from typing import Any, overload

from pydantic import BaseModel

from xmemory._deprecation import print_deprecation
from xmemory._models import (
    AgentSetupResult,
    AsyncWriteResult,
    DescribeResult,
    ExtractionLogic,
    InstanceSchemaInfo,
    ReadMode,
    ReadResult,
    ReadScope,
    RelatedTypesMode,
    WriteScope,
    SetupFormat,
    WriteMutation,
    WriteResult,
    WriteStatusResult,
    _ReadRequest,
    _WriteRequest,
    _WriteStatusRequest,
)
from xmemory._schema_evolution import (
    ApplyPendingDecisionsResult,
    DecideSuggestionsResult,
    DecisionInput,
    ReviewSuggestionsResult,
    _ApplyPendingDecisionsRequest,
    _DecideSuggestionsRequest,
    _ReviewSuggestionsRequest,
)
from xmemory._transport import AsyncTransport, SyncTransport

_DEFAULT_DESCRIBE_TTL_SECONDS: float = 300.0  # 5 minutes


def _warn_if_extraction_logic(extraction_logic: ExtractionLogic | None) -> None:
    """Print a deprecation notice when a caller still passes ``extraction_logic``, which is never sent."""
    if extraction_logic is not None:
        print_deprecation("`extraction_logic` is ignored and will be removed in a future release; leave it out.")


def _build_write_request(
    text: str,
    structured_mutations: list[WriteMutation | dict[str, Any]] | None,
    extraction_logic: ExtractionLogic | None,
    diff_engine: bool | None,
    scope: WriteScope | None,
    reference_date: date | str | None = None,
    locale: str | None = None,
    timezone: str | None = None,
) -> _WriteRequest:
    """Validate the text/structured_mutations exclusivity and build the request body.

    ``reference_date``, ``locale`` and ``timezone`` are sent only when given and not empty; a ``date`` goes as
    ``YYYY-MM-DD``, and a ``datetime`` as its day."""
    _warn_if_extraction_logic(extraction_logic)
    if bool(text) == (structured_mutations is not None):
        raise ValueError("Provide exactly one of 'text' or 'structured_mutations'.")
    if structured_mutations is not None and not structured_mutations:
        raise ValueError("'structured_mutations' must contain at least one mutation.")
    # Structured mutations bypass extraction, so there is nothing for a scope to
    # anchor; the server rejects the combination and so does this.
    if scope is not None and structured_mutations is not None:
        raise ValueError("'scope' and 'structured_mutations' are mutually exclusive.")
    return _WriteRequest(
        text=text,
        use_diff_engine=diff_engine,
        structured_mutations=None if structured_mutations is None else [
            m.model_dump() if isinstance(m, BaseModel) else m for m in structured_mutations
        ],
        scope=scope,
        reference_date=_iso_day(reference_date) or None,
        locale=locale or None,
        timezone=timezone or None,
    )


def _iso_day(reference_date: date | str | None) -> str | None:
    """``reference_date`` as the server takes it: a ``date`` as ``YYYY-MM-DD``, a ``datetime`` as its own calendar
    day, anything else as given."""
    if isinstance(reference_date, datetime):
        return reference_date.date().isoformat()
    if isinstance(reference_date, date):
        return reference_date.isoformat()
    return reference_date


class InstanceAPI:
    """Instance-bound client for data operations (sync)."""

    def __init__(self, instance_id: str, transport: SyncTransport) -> None:
        self._id = instance_id
        self._t = transport
        self._describe_cache: DescribeResult | None = None
        self._describe_cache_at: float = 0.0
        self._describe_ttl: float = _DEFAULT_DESCRIBE_TTL_SECONDS
        self._describe_lock = threading.Lock()

    @property
    def id(self) -> str:
        return self._id

    # -- Data operations ------------------------------------------------------

    def read(
        self,
        query: str,
        *,
        read_mode: ReadMode = ReadMode.SINGLE_ANSWER,
        scope: ReadScope | None = None,
        include_related_types: RelatedTypesMode | None = None,
        related_types_depth: int | None = None,
        read_id: str | None = None,
        timeout: float | None = None,
    ) -> ReadResult:
        """Query this instance and return a structured answer.

        In ``single-answer`` mode ``reader_result`` is the prose answer. In
        ``raw-tables`` / ``xresponse`` mode its value is the answer: rows; the
        empty result when the query executed and matched nothing; ``None`` when
        the schema provably cannot represent the concept. A read that answered
        nothing because every sub-query's SQL failed raises
        :class:`XmemoryAPIError` with ``status`` 422 and ``code``
        ``"INVALID_INPUT"``. See :class:`ReadResult`.

        Pass ``scope`` (a :class:`ReadScope` of concrete :class:`ScopeObject`\\ s,
        each identified by its user-defined primary key) to restrict the read;
        set ``ReadScope.relations_scope='all_relations'`` to also expose relations among them.

        Pass ``include_related_types=RelatedTypesMode.TYPES`` to also get
        :attr:`ReadResult.related_types`: the object types the read touched, the
        fields it did not return, and the object types a declared relation links
        them to, so a follow-up read can be deliberate. Needs ``instance.get``
        on the API key; see :class:`RelatedTypesMode`. ``related_types_depth``
        (1 to 3; the server serves one level when it is unset) follows the
        relations further: every catalog entry then carries its ``distance``
        from the touched types and, below the last level, its own ``related``
        edges; see :class:`RelatedTypes`.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/read", ReadResult,
            body=_ReadRequest(
                query=query,
                mode=read_mode,
                scope=scope,
                read_id=read_id,
                include_related_types=include_related_types,
                related_types_depth=related_types_depth,
            ),
            timeout=timeout,
        )

    # The two signatures callers see, a structured write's and one that takes either form, leave out an argument kept
    # for the server's own use. The second is the implementation's own without it, so a callback typed to take both
    # forms still takes this method. The implementation still takes and sends the argument, so no call that worked
    # stops working.
    @overload
    def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]],
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult: ...

    @overload
    def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult: ...

    def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        diff_engine: bool | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult:
        """Write to this instance: extract from free text, or apply structured mutations.

        Pass ``text`` to extract structured data from free-form text, or
        ``structured_mutations`` — a list of :class:`ObjectMutation` /
        :class:`RelationMutation` (or equivalent plain dicts in the wire form,
        e.g. ``{"object_mutation": {"object_type": "person", "update":
        {"key": {...}, "values": {...}}}}``) — to apply deterministic,
        LLM-free edits. Exactly
        one of the two must be provided. Mutations are applied in list order;
        later mutations may reference objects created earlier in the batch, and
        a ``None`` value in a mutation's ``values`` clears that field.

        ``extraction_logic`` is accepted and ignored, with a deprecation notice; leave it out.

        ``reference_date``, ``locale`` and ``timezone`` say when and where the
        text was written; each is sent only when given and not empty, and a
        write naming none of them runs as before. ``reference_date``, a
        ``datetime.date`` (a ``datetime`` sends its day) or a ``YYYY-MM-DD``
        string, is the day the text was written: a date the text
        gives without a year, or counts from when it was written ("tomorrow",
        "next week"), is resolved from it, unless the text states its own date;
        it reads a text write only, as structured mutations give their dates in
        full. Left out, a text write is dated by the day it arrives in
        ``timezone``, else in UTC. ``locale``, a BCP 47 tag such as ``"en-GB"`` or ``"de-DE"`` in any
        case, fills in what the schema leaves open in the values this write
        gives to a field that declares a ``format``: an all-digit date's order
        (``03/04/2026``) on a ``date`` or ``datetime`` format, the decimal mark
        on a ``number`` format, and the country of a phone number written
        without one on a ``phone`` format. The field's own format decides first,
        then, for an all-digit date's order only, what its description writes
        (such as ``DD/MM/YYYY``), then the schema's locale; the write's locale
        settles only what none of them says. A description never sets the
        decimal mark or a phone number's country. ``timezone``, an IANA name
        such as ``"Europe/Paris"``, is the zone of the dates and times this
        write gives to a field with a ``datetime`` or ``time`` format, where
        neither the value nor the schema states one: a zone or offset the value
        states comes first, then the field's format, then the schema's zone. A
        field that declares no ``format`` reads its values as before, and
        values already stored are never read in either. A bare language such as ``"en"``, a tag the server does not
        accept, or an unknown or wrongly cased zone name is refused before
        anything is written: the call raises `WriteRejectedError` with ``status``
        422, and a refused locale's message lists the accepted tags.

        A ``str`` field whose schema declares a ``merge`` takes a text write's
        value merged into the text already stored, instead of replacing it.
        Where a merge that changed the field found the two contradicting,
        ``result.changes["merge_contradictions"]`` says what each said and which
        one it kept; an absent key does not prove they agreed, since a merge that
        failed, appended, or left the stored text unchanged reports none. Only
        text writes merge; ``structured_mutations`` replace the value as the server checks it: a value that
        names an allowed value in another case, with accents, or with spaces around it is stored as that value.

        Deleting a record never deletes the records linked to it: the relation's
        ``on_delete`` removes or clears each link, and the write lists those
        links under ``result.changes["deleted"]["relations"]`` (a link the same
        write also states may be reported under ``relationship_outcomes`` as
        well, or instead).
        A stored record left with no link of a relation it had one of is listed
        in ``result.changes["orphaned_records"]``, so you can decide whether it
        still belongs. The key is omitted when there is none and by a server
        that predates the report, so a missing key means none reported.

        Pass ``scope`` — a `WriteScope` of concrete existing objects, each named
        by its user-defined primary key — to anchor a text write to them. The
        write is then confined to the scope: it may only modify or delete the
        scoped objects and create new objects and relations anchored to them.
        Extraction is unchanged by a scope — it runs on the text alone, so the
        text still names the objects it means. What a change outside that
        confinement costs is the scope's ``mode``: under ``"reject"`` (the
        default) a write that would touch any other existing object fails; under
        ``"drop"`` that change, and any change that depended on it, is left out
        and reported under ``result.changes["skipped_out_of_scope"]`` while the
        rest of the write applies, and only records the scope names by primary
        key may be created — a scoped record need not exist yet, so "create or
        update exactly this record" is one call. Scope applies to text writes
        only, and it additionally requires read permission on the instance: the
        response carries the previous value of every field the write changed,
        and resolving a scope answers whether each named object is stored.

        Every write joins the instance's write queue, text and structured alike,
        and `write_async` writes too. Queued writes are processed in parallel but
        applied one at a time, in the order they were queued; this call returns
        once its own write is applied, after every write queued before it.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/write", WriteResult,
            body=_build_write_request(
                text, structured_mutations, extraction_logic, diff_engine, scope, reference_date, locale, timezone
            ),
            timeout=timeout,
            write=True,
        )

    @overload
    def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]],
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult: ...

    @overload
    def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult: ...

    def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        diff_engine: bool | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult:
        """Submit a write job and return immediately with a write_id for polling.

        Accepts the same ``text`` / ``structured_mutations`` dual input as
        `write` (exactly one of the two), and the same ``scope``,
        ``reference_date``, ``locale`` and ``timezone``; a refused locale or zone
        raises before there is a write to poll. Under the
        default ``"reject"`` mode a scope violation is reported by `write_status`
        as a failed write; under ``"drop"`` the write completes and
        `write_status` carries what it skipped on ``changes``.

        Returns once the write is queued. Writes to an instance — sync and async,
        text and structured — share one queue: they are processed in parallel
        but applied one at a time, in the order they were queued. The order is
        the order the server receives them, so wait for this call to return
        before sending a write that must apply after it.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/write_async", AsyncWriteResult,
            body=_build_write_request(
                text, structured_mutations, extraction_logic, diff_engine, scope, reference_date, locale, timezone
            ),
            timeout=timeout,
            write=True,
        )

    def write_status(self, write_id: str, *, timeout: float | None = None) -> WriteStatusResult:
        """Poll the status of an async write job.

        Once the write completes, ``changes`` carries the same summary a
        synchronous `write` returns — including a drop-mode scoped write's
        ``skipped_out_of_scope``, which no other call can surface for it.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/write_status", WriteStatusResult,
            body=_WriteStatusRequest(write_id=write_id),
            timeout=timeout,
        )

    def get_schema(self, *, timeout: float | None = None) -> InstanceSchemaInfo:
        """Get the current schema of this instance."""
        return self._t.request_one(
            "GET", f"/instances/{self._id}/schema", InstanceSchemaInfo, timeout=timeout,
        )

    # -- Schema evolution (suggestion engine) ---------------------------------

    def review_suggestions(
        self, *, session_id: str | None = None, timeout: float | None = None,
    ) -> ReviewSuggestionsResult:
        """Return the current consolidated schema-improvement proposal.

        Step 1 of the suggestion-engine flow. The result's
        ``proposal.proposal_version`` is the optimistic-concurrency token you
        pass to :meth:`decide_suggestions` and :meth:`apply_pending_decisions`.
        ``status == "evolution_in_progress"`` means a migration is in flight —
        back off for ``retry_after_seconds`` and retry.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/review", ReviewSuggestionsResult,
            body=_ReviewSuggestionsRequest(session_id=session_id),
            timeout=timeout,
        )

    def decide_suggestions(
        self,
        proposal_version: str,
        decisions: list[DecisionInput],
        *,
        session_id: str | None = None,
        timeout: float | None = None,
    ) -> DecideSuggestionsResult:
        """Record accept/reject/defer decisions for proposal items (step 2).

        ``proposal_version`` must be the token from the latest
        :meth:`review_suggestions`; a stale token raises ``XmemoryAPIError``
        with ``code == "stale_proposal_version"``. The result's
        ``next_proposal_version`` can be passed straight to
        :meth:`apply_pending_decisions`.
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/decide", DecideSuggestionsResult,
            body=_DecideSuggestionsRequest(
                proposal_version=proposal_version, decisions=decisions, session_id=session_id,
            ),
            timeout=timeout,
        )

    def apply_pending_decisions(
        self, proposal_version: str, *, session_id: str | None = None, timeout: float | None = None,
    ) -> ApplyPendingDecisionsResult:
        """Commit accepted decisions as a single migration (step 3).

        ``status == "nothing_to_apply"`` means no accepted items were left.
        A stale ``proposal_version`` or an unmet dependency raises
        ``XmemoryAPIError`` (``code == "stale_proposal_version"`` /
        ``"dependency_closure_failed"``).
        """
        return self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/apply", ApplyPendingDecisionsResult,
            body=_ApplyPendingDecisionsRequest(proposal_version=proposal_version, session_id=session_id),
            timeout=timeout,
        )

    # -- Describe (agent tool descriptions) -----------------------------------

    def describe(self, *, timeout: float | None = None) -> DescribeResult:
        """Return the agent-facing tool descriptions for this instance.

        The instance's schema comes back in :attr:`DescribeResult.schema_summary`.

        Results are cached locally with a TTL (default 5 min).
        Call ``clear_describe_cache()`` to force a refresh.
        Thread-safe.
        """
        with self._describe_lock:
            now = time.monotonic()
            if self._describe_cache is not None and (now - self._describe_cache_at) < self._describe_ttl:
                return self._describe_cache
        result = self._t.request_one(
            "GET", f"/instances/{self._id}/describe", DescribeResult, timeout=timeout,
        )
        with self._describe_lock:
            self._describe_cache = result
            self._describe_cache_at = time.monotonic()
        return result

    def setup_instructions(
        self,
        *,
        format: SetupFormat | str = SetupFormat.AGENT,
        timeout: float | None = None,
    ) -> AgentSetupResult:
        """How to connect *this* instance somewhere else, most likely surface first.

        Answers "how do I also reach this memory on my desktop, or in another editor" —
        not how to reach it from here, which this handle already does. The same payload
        ``get_setup_instructions`` serves over MCP and ``xmemcli instance setup`` prints.

        **Carries no credential.** The steps tell a reader to sign in themselves, out of
        band, so nothing returned here is a secret.

        Not cached, unlike :meth:`describe`: it is computed from the instance's current
        metadata, so an owner who edits a surface hint expects the next call to show it.

        ``format=SetupFormat.PROJECT`` additionally returns the files a customer commits
        so a whole team gets this instance. Check :attr:`AgentSetupResult.format` on the
        way out rather than assuming: a server older than that parameter ignores it and
        still answers 200, so asking is not the same as receiving.
        """
        return self._t.request_one(
            "GET",
            f"/instances/{self._id}/agent_setup",
            AgentSetupResult,
            params={"format": format.value if isinstance(format, SetupFormat) else format},
            timeout=timeout,
        )

    def clear_describe_cache(self) -> None:
        """Clear the cached describe result so the next ``describe()`` call fetches fresh data."""
        with self._describe_lock:
            self._describe_cache = None
            self._describe_cache_at = 0.0


class AsyncInstanceAPI:
    """Instance-bound client for data operations (async)."""

    def __init__(self, instance_id: str, transport: AsyncTransport) -> None:
        self._id = instance_id
        self._t = transport
        self._describe_cache: DescribeResult | None = None
        self._describe_cache_at: float = 0.0
        self._describe_ttl: float = _DEFAULT_DESCRIBE_TTL_SECONDS

    @property
    def id(self) -> str:
        return self._id

    # -- Data operations ------------------------------------------------------

    async def read(
        self,
        query: str,
        *,
        read_mode: ReadMode = ReadMode.SINGLE_ANSWER,
        scope: ReadScope | None = None,
        include_related_types: RelatedTypesMode | None = None,
        related_types_depth: int | None = None,
        read_id: str | None = None,
        timeout: float | None = None,
    ) -> ReadResult:
        """Query this instance and return a structured answer.

        In ``single-answer`` mode ``reader_result`` is the prose answer. In
        ``raw-tables`` / ``xresponse`` mode its value is the answer: rows; the
        empty result when the query executed and matched nothing; ``None`` when
        the schema provably cannot represent the concept. A read that answered
        nothing because every sub-query's SQL failed raises
        :class:`XmemoryAPIError` with ``status`` 422 and ``code``
        ``"INVALID_INPUT"``. See :class:`ReadResult`.

        Pass ``scope`` (a :class:`ReadScope` of concrete :class:`ScopeObject`\\ s,
        each identified by its user-defined primary key) to restrict the read;
        set ``ReadScope.relations_scope='all_relations'`` to also expose relations among them.

        Pass ``include_related_types=RelatedTypesMode.TYPES`` to also get
        :attr:`ReadResult.related_types`: the object types the read touched, the
        fields it did not return, and the object types a declared relation links
        them to, so a follow-up read can be deliberate. Needs ``instance.get``
        on the API key; see :class:`RelatedTypesMode`. ``related_types_depth``
        (1 to 3; the server serves one level when it is unset) follows the
        relations further: every catalog entry then carries its ``distance``
        from the touched types and, below the last level, its own ``related``
        edges; see :class:`RelatedTypes`.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/read", ReadResult,
            body=_ReadRequest(
                query=query,
                mode=read_mode,
                scope=scope,
                read_id=read_id,
                include_related_types=include_related_types,
                related_types_depth=related_types_depth,
            ),
            timeout=timeout,
        )

    # As InstanceAPI.write's: the signatures callers see leave that argument out, and it is still taken.
    @overload
    async def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]],
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult: ...

    @overload
    async def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult: ...

    async def write(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        diff_engine: bool | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> WriteResult:
        """Write to this instance: extract from free text, or apply structured mutations.

        Pass ``text`` to extract structured data from free-form text, or
        ``structured_mutations`` — a list of :class:`ObjectMutation` /
        :class:`RelationMutation` (or equivalent plain dicts in the wire form,
        e.g. ``{"object_mutation": {"object_type": "person", "update":
        {"key": {...}, "values": {...}}}}``) — to apply deterministic,
        LLM-free edits. Exactly
        one of the two must be provided. Mutations are applied in list order;
        later mutations may reference objects created earlier in the batch, and
        a ``None`` value in a mutation's ``values`` clears that field.

        ``extraction_logic`` is accepted and ignored, with a deprecation notice; leave it out.

        ``reference_date``, ``locale`` and ``timezone`` say when and where the
        text was written; each is sent only when given and not empty, and a
        write naming none of them runs as before. ``reference_date``, a
        ``datetime.date`` (a ``datetime`` sends its day) or a ``YYYY-MM-DD``
        string, is the day the text was written: a date the text
        gives without a year, or counts from when it was written ("tomorrow",
        "next week"), is resolved from it, unless the text states its own date;
        it reads a text write only, as structured mutations give their dates in
        full. Left out, a text write is dated by the day it arrives in
        ``timezone``, else in UTC. ``locale``, a BCP 47 tag such as ``"en-GB"`` or ``"de-DE"`` in any
        case, fills in what the schema leaves open in the values this write
        gives to a field that declares a ``format``: an all-digit date's order
        (``03/04/2026``) on a ``date`` or ``datetime`` format, the decimal mark
        on a ``number`` format, and the country of a phone number written
        without one on a ``phone`` format. The field's own format decides first,
        then, for an all-digit date's order only, what its description writes
        (such as ``DD/MM/YYYY``), then the schema's locale; the write's locale
        settles only what none of them says. A description never sets the
        decimal mark or a phone number's country. ``timezone``, an IANA name
        such as ``"Europe/Paris"``, is the zone of the dates and times this
        write gives to a field with a ``datetime`` or ``time`` format, where
        neither the value nor the schema states one: a zone or offset the value
        states comes first, then the field's format, then the schema's zone. A
        field that declares no ``format`` reads its values as before, and
        values already stored are never read in either. A bare language such as ``"en"``, a tag the server does not
        accept, or an unknown or wrongly cased zone name is refused before
        anything is written: the call raises `WriteRejectedError` with ``status``
        422, and a refused locale's message lists the accepted tags.

        A ``str`` field whose schema declares a ``merge`` takes a text write's
        value merged into the text already stored, instead of replacing it.
        Where a merge that changed the field found the two contradicting,
        ``result.changes["merge_contradictions"]`` says what each said and which
        one it kept; an absent key does not prove they agreed, since a merge that
        failed, appended, or left the stored text unchanged reports none. Only
        text writes merge; ``structured_mutations`` replace the value as the server checks it: a value that
        names an allowed value in another case, with accents, or with spaces around it is stored as that value.

        Deleting a record never deletes the records linked to it: the relation's
        ``on_delete`` removes or clears each link, and the write lists those
        links under ``result.changes["deleted"]["relations"]`` (a link the same
        write also states may be reported under ``relationship_outcomes`` as
        well, or instead).
        A stored record left with no link of a relation it had one of is listed
        in ``result.changes["orphaned_records"]``, so you can decide whether it
        still belongs. The key is omitted when there is none and by a server
        that predates the report, so a missing key means none reported.

        Pass ``scope`` — a `WriteScope` of concrete existing objects, each named
        by its user-defined primary key — to anchor a text write to them. The
        write is then confined to the scope: it may only modify or delete the
        scoped objects and create new objects and relations anchored to them.
        Extraction is unchanged by a scope — it runs on the text alone, so the
        text still names the objects it means. What a change outside that
        confinement costs is the scope's ``mode``: under ``"reject"`` (the
        default) a write that would touch any other existing object fails; under
        ``"drop"`` that change, and any change that depended on it, is left out
        and reported under ``result.changes["skipped_out_of_scope"]`` while the
        rest of the write applies, and only records the scope names by primary
        key may be created — a scoped record need not exist yet, so "create or
        update exactly this record" is one call. Scope applies to text writes
        only, and it additionally requires read permission on the instance: the
        response carries the previous value of every field the write changed,
        and resolving a scope answers whether each named object is stored.

        Every write joins the instance's write queue, text and structured alike,
        and `write_async` writes too. Queued writes are processed in parallel but
        applied one at a time, in the order they were queued; this call returns
        once its own write is applied, after every write queued before it.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/write", WriteResult,
            body=_build_write_request(
                text, structured_mutations, extraction_logic, diff_engine, scope, reference_date, locale, timezone
            ),
            timeout=timeout,
            write=True,
        )

    @overload
    async def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]],
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult: ...

    @overload
    async def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult: ...

    async def write_async(
        self,
        text: str = "",
        *,
        structured_mutations: list[WriteMutation | dict[str, Any]] | None = None,
        extraction_logic: ExtractionLogic | None = None,
        diff_engine: bool | None = None,
        scope: WriteScope | None = None,
        reference_date: date | str | None = None,
        locale: str | None = None,
        timezone: str | None = None,
        timeout: float | None = None,
    ) -> AsyncWriteResult:
        """Submit a write job and return immediately with a write_id for polling.

        Accepts the same ``text`` / ``structured_mutations`` dual input as
        `write` (exactly one of the two), and the same ``scope``,
        ``reference_date``, ``locale`` and ``timezone``; a refused locale or zone
        raises before there is a write to poll. Under the
        default ``"reject"`` mode a scope violation is reported by `write_status`
        as a failed write; under ``"drop"`` the write completes and
        `write_status` carries what it skipped on ``changes``.

        Returns once the write is queued. Writes to an instance — sync and async,
        text and structured — share one queue: they are processed in parallel
        but applied one at a time, in the order they were queued. The order is
        the order the server receives them, so wait for this call to return
        before sending a write that must apply after it.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/write_async", AsyncWriteResult,
            body=_build_write_request(
                text, structured_mutations, extraction_logic, diff_engine, scope, reference_date, locale, timezone
            ),
            timeout=timeout,
            write=True,
        )

    async def write_status(self, write_id: str, *, timeout: float | None = None) -> WriteStatusResult:
        """Poll the status of an async write job.

        Once the write completes, ``changes`` carries the same summary a
        synchronous `write` returns — including a drop-mode scoped write's
        ``skipped_out_of_scope``, which no other call can surface for it.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/write_status", WriteStatusResult,
            body=_WriteStatusRequest(write_id=write_id),
            timeout=timeout,
        )

    async def get_schema(self, *, timeout: float | None = None) -> InstanceSchemaInfo:
        """Get the current schema of this instance."""
        return await self._t.request_one(
            "GET", f"/instances/{self._id}/schema", InstanceSchemaInfo, timeout=timeout,
        )

    # -- Schema evolution (suggestion engine) ---------------------------------

    async def review_suggestions(
        self, *, session_id: str | None = None, timeout: float | None = None,
    ) -> ReviewSuggestionsResult:
        """Return the current consolidated schema-improvement proposal.

        Step 1 of the suggestion-engine flow. The result's
        ``proposal.proposal_version`` is the optimistic-concurrency token you
        pass to :meth:`decide_suggestions` and :meth:`apply_pending_decisions`.
        ``status == "evolution_in_progress"`` means a migration is in flight —
        back off for ``retry_after_seconds`` and retry.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/review", ReviewSuggestionsResult,
            body=_ReviewSuggestionsRequest(session_id=session_id),
            timeout=timeout,
        )

    async def decide_suggestions(
        self,
        proposal_version: str,
        decisions: list[DecisionInput],
        *,
        session_id: str | None = None,
        timeout: float | None = None,
    ) -> DecideSuggestionsResult:
        """Record accept/reject/defer decisions for proposal items (step 2).

        ``proposal_version`` must be the token from the latest
        :meth:`review_suggestions`; a stale token raises ``XmemoryAPIError``
        with ``code == "stale_proposal_version"``. The result's
        ``next_proposal_version`` can be passed straight to
        :meth:`apply_pending_decisions`.
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/decide", DecideSuggestionsResult,
            body=_DecideSuggestionsRequest(
                proposal_version=proposal_version, decisions=decisions, session_id=session_id,
            ),
            timeout=timeout,
        )

    async def apply_pending_decisions(
        self, proposal_version: str, *, session_id: str | None = None, timeout: float | None = None,
    ) -> ApplyPendingDecisionsResult:
        """Commit accepted decisions as a single migration (step 3).

        ``status == "nothing_to_apply"`` means no accepted items were left.
        A stale ``proposal_version`` or an unmet dependency raises
        ``XmemoryAPIError`` (``code == "stale_proposal_version"`` /
        ``"dependency_closure_failed"``).
        """
        return await self._t.request_one(
            "POST", f"/instances/{self._id}/suggestions/apply", ApplyPendingDecisionsResult,
            body=_ApplyPendingDecisionsRequest(proposal_version=proposal_version, session_id=session_id),
            timeout=timeout,
        )

    # -- Describe (agent tool descriptions) -----------------------------------

    async def describe(self, *, timeout: float | None = None) -> DescribeResult:
        """Return the agent-facing tool descriptions for this instance.

        The instance's schema comes back in :attr:`DescribeResult.schema_summary`.

        Results are cached locally with a TTL (default 5 min).
        Call ``clear_describe_cache()`` to force a refresh.
        """
        now = time.monotonic()
        if self._describe_cache is not None and (now - self._describe_cache_at) < self._describe_ttl:
            return self._describe_cache
        result = await self._t.request_one(
            "GET", f"/instances/{self._id}/describe", DescribeResult, timeout=timeout,
        )
        self._describe_cache = result
        self._describe_cache_at = now
        return result

    async def setup_instructions(
        self,
        *,
        format: SetupFormat | str = SetupFormat.AGENT,
        timeout: float | None = None,
    ) -> AgentSetupResult:
        """Async counterpart of :meth:`InstanceAPI.setup_instructions`."""
        return await self._t.request_one(
            "GET",
            f"/instances/{self._id}/agent_setup",
            AgentSetupResult,
            params={"format": format.value if isinstance(format, SetupFormat) else format},
            timeout=timeout,
        )

    def clear_describe_cache(self) -> None:
        """Clear the cached describe result so the next ``describe()`` call fetches fresh data."""
        self._describe_cache = None
        self._describe_cache_at = 0.0