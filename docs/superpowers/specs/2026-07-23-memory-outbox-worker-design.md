# Cross-Review Memory Outbox Worker Design

> Status: approved conversational design; implementation pending spec review
> Date: 2026-07-23
> Scope: Phase 3 Day 3, the first online delivery loop after cross-review memory persistence

## 1. Goal

Deliver one reliable online loop from a committed MySQL `transactional_outbox` item to the private Elasticsearch interview-memory index:

```text
MySQL outbox INDEX_UPSERT
  -> lease with owner scope
  -> build deterministic private memory documents
  -> Elasticsearch bulk index
  -> mark sent, or retry/dead-letter
```

The worker must preserve the existing architecture: MySQL memory events and projections remain the source of truth, Elasticsearch remains a rebuildable derived index, and Elasticsearch failure must not block interview-review completion.

## 2. Scope and non-goals

### In scope

- A standalone Go worker entry point for `INDEX_UPSERT` outbox items.
- Reuse of the existing MySQL lease, completion, retry, and dead-letter state transitions.
- Deterministic document IDs in the form `memory:<owner_id>:<event_id>:<fact_index>`.
- Owner-scoped event loading and document construction from accepted memory candidates.
- An injected Elasticsearch bulk transport for unit tests plus a real HTTP transport for local operation.
- Bounded polling, graceful stop, and explicit worker errors.
- Tests for owner isolation, idempotent document IDs, successful completion, transient retry, and max-attempt dead-letter behavior.

### Out of scope

- `OWNER_REBUILD` processing for manual corrections.
- `INDEX_INVALIDATE` processing.
- Automatic index creation or mapping bootstrap; the existing private mapping/bootstrap remains the prerequisite.
- Next-review Retrieve context injection, MySQL fallback orchestration, backend APIs, or frontend pages.
- Changes to the frozen business API or schema contracts.

## 3. Architecture

Add a small `backend/internal/memoryworker` package with three boundaries:

1. `OutboxStore`: lists eligible owners, leases one item, and completes or fails a lease through `MemoryPersistenceRepo`.
2. `MemoryEventSource`: loads the owner-scoped memory event and its accepted candidates needed to build documents.
3. `MemoryIndexSink`: sends one bulk request and returns a typed success/failure result.

The worker depends on interfaces, so tests do not need MySQL or Elasticsearch. The command wiring uses the existing backend DB configuration and a minimal HTTP client against the configured private ES index alias. The worker is a separate process rather than an HTTP request goroutine, so restarts and multiple instances are handled by the MySQL lease.

The first version processes only `INDEX_UPSERT`. If it leases another operation, it fails the item with a typed unsupported-operation error; it must not silently mark unsupported work as sent.

## 4. Processing flow

For each poll cycle:

1. Find owners with ready `pending` or `retry` items, including expired leases.
2. Lease one item using a unique token and bounded lease duration.
3. Verify the leased item is `INDEX_UPSERT` and has an event ID.
4. Load the event by both owner ID and event ID. Reject missing or mismatched data.
5. Decode only accepted candidates from the persisted normalized event payload. Build one document per fact, preserving event status and current retrievable status.
6. Use stable document IDs and send an Elasticsearch `_bulk` request to the configured private alias.
7. Mark the exact lease `sent` only after every bulk item succeeds.
8. On a transient transport or item-level ES error, call the existing failure transition. Exponential backoff and the attempt limit remain owned by the repository.
9. On malformed data or unsupported operation, record a bounded typed error and use the same retry/dead-letter transition; no item is acknowledged without a successful index operation.

The worker does not wrap the ES call and outbox status update in one transaction. The stable document ID makes a repeated ES write safe, and the lease token prevents a stale worker from acknowledging another worker's lease.

## 5. Data and privacy boundary

Documents contain only the already-approved memory fact fields required by the existing private mapping: owner ID, event/fact identity, subject type, fingerprint, aliases, topic key, title, observation, status, event status, creation time, content, and optional embedding. The worker must not add report payloads, resume text, Notion content, prompts, secrets, or raw model responses.

All source queries include the owner ID. The worker never accepts an owner ID from a queue payload without checking it against the leased row and loaded event.

## 6. Failure semantics

- ES HTTP/network failures and bulk item errors are retryable.
- Invalid persisted event payloads and owner mismatches are recorded as bounded worker errors and retried until the existing attempt limit moves them to `dead_letter`.
- A successful bulk response with any item error is not success.
- A lease expiration can be reclaimed by another worker.
- Completion with a wrong owner, outbox ID, or lease token fails closed.
- Unsupported operations remain visible in outbox status and are never acknowledged as sent.

## 7. Verification

### Offline tests

- `go test ./...` covers worker behavior with fake store, event source, and ES sink.
- `go vet ./...` covers the worker and command wiring.
- `git diff --check` validates formatting.

### Local online acceptance

With MySQL and the private Elasticsearch profile running:

1. Create or reuse a committed memory event that produces an `INDEX_UPSERT` outbox row.
2. Start the worker with the local DB DSN and private ES URL/alias.
3. Confirm the outbox row transitions from `pending`/`retry` to `sent`.
4. Query the private index and verify the stable document ID, owner field, and retrievable status.
5. Stop ES, create a second pending item, and confirm the row enters `retry` with an error and is later reclaimable.

The online result must distinguish "worker code/tests pass" from "real MySQL and Elasticsearch delivery pass".

## 8. Acceptance boundary for this Day

This Day is complete when the worker package and standalone command pass offline tests and one real `INDEX_UPSERT` item is delivered from MySQL to the private ES index with the expected owner-scoped document ID. Correction rebuilds, live Retrieve fallback, and multi-review browser verification remain later closures.
