# Cross-Review Memory Correction Outbox Worker Design

> Status: approved by user; implementation pending
> Date: 2026-07-23
> Scope: Phase 3 correction delivery closure after `INDEX_UPSERT`

## 1. Goal

Complete the derived-index delivery path for immutable memory corrections without changing the frozen API or schema contracts:

```text
MySQL correction event + projection + outbox
  -> owner-scoped lease
  -> INDEX_INVALIDATE or OWNER_REBUILD
  -> private Elasticsearch alias
  -> sent, retry, or dead-letter
```

MySQL remains the source of truth. Elasticsearch is a rebuildable, eventually consistent retrieval projection.

## 2. Operation policy

- `MARK_INVALID`, `ARCHIVE`, and `MERGE` corrections enqueue `INDEX_INVALIDATE` because their current retrieval documents can be removed by a bounded owner-scoped query.
- `RESTORE` enqueues `OWNER_REBUILD` because the correct result depends on replaying all events and active corrections, not only adding one document back.
- Existing `INDEX_UPSERT` behavior remains unchanged for new memory events.
- A correction outbox row uses `aggregate_type=memory_correction_event` and `aggregate_id=correction_event.id`. Event outbox rows continue using `aggregate_type=memory_event` and `event_id`.

## 3. Worker architecture

The existing worker keeps the lease, retry, dead-letter, and completion boundaries. Its source and sink interfaces expand only for correction delivery:

1. `MemoryEventSource` loads one owner-scoped event, all owner-scoped events, and one owner-scoped correction.
2. `INDEX_INVALIDATE` builds a delete-by-query body containing the private alias and mandatory `owner_id` filter. The target filter is:
   - `memory_event`: exact `event_id`;
   - `finding`: exact `canonical_fingerprint`;
   - `topic_mastery`: exact `topic_key`.
3. `OWNER_REBUILD` deletes all documents for the leased owner, replays the owner event/correction history using the existing memory engine, and bulk indexes only facts whose event status is `effective` and fact status is retrievable (`active`, `improved`, or `regressed`).
4. Every ES request is acknowledged only after the HTTP response and all item/failure fields pass validation. A failed request uses the existing bounded error and exponential retry transition.

The rebuild does not write MySQL projections. It only derives documents from the already committed owner history. Stable IDs remain `memory:<owner_id>:<event_id>:<fact_index>`.

## 4. Consistency and privacy

- The worker always checks the leased outbox owner against the loaded event or correction owner.
- All delete, rebuild, and source queries are owner-scoped; no client-provided owner is trusted.
- Invalid, archived, merged, superseded, and invalidated facts remain auditable in MySQL but are excluded from default ES retrieval.
- The worker never sends interview raw files, resume text, Notion content, prompts, credentials, or full model responses to Elasticsearch.
- A temporary gap between MySQL commit and ES delivery is expected. MySQL remains authoritative while retry or rebuild repairs the derived index.

## 5. Verification

### Unit and integration tests

- Dispatches `INDEX_UPSERT`, `INDEX_INVALIDATE`, and `OWNER_REBUILD` correctly.
- Builds owner-scoped delete-by-query bodies and rejects invalid target identity.
- Rebuilds only effective/retrievable facts and preserves stable document IDs.
- Rejects owner mismatch and ES HTTP, timeout, response, and item failures through retry.
- Covers restore rebuilding a previously invalidated fact and preserving another owner's documents.

### Local online acceptance

1. Deliver a normal memory event and confirm its stable document in the private index.
2. Create a `MARK_INVALID` correction, run the worker, and confirm the owner-scoped document is no longer retrievable.
3. Create a matching `RESTORE` correction, run the worker, and confirm rebuild restores only the valid owner facts.
4. Confirm correction outbox rows become `sent`; stop ES once and confirm a leased item becomes `retry` without changing MySQL projection state.

No API, schema, frontend, Notion, or public-index changes are part of this closure.
