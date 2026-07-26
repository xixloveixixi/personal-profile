# Notion Periodic Incremental Sync Design

## Goal

Keep the production private Notion parent-child index aligned with the configured
Notion database without requiring a manual rebuild. The sync interval is
configurable, but must be between 24 and 48 hours; the production default is 36
hours.

## Scope

In scope:

- A dedicated Agent-service script with `--once` and `--loop` modes.
- Immediate execution when the loop starts, followed by the configured interval.
- Reuse of the existing Notion provider, parent-child chunker, v2 snapshot reader,
  embedding provider, and v2 Elasticsearch writer.
- Incremental page behavior: unchanged pages are skipped, edited pages are
  re-chunked and re-embedded, and pages no longer returned by Notion are removed.
- A post-write v2 scope verification for parent-child and child-vector integrity.
- A dedicated `notion-sync` Docker Compose service using the same Agent image.

Out of scope:

- Go API, MySQL schema, frontend changes, or public knowledge indexes.
- Automatic alias switching or full-index rebuilds.
- Persisting a new sync-history table. Container logs and process exit status are
  the operational record for this first version.

## Architecture and data flow

The `notion-sync` service runs `python -m scripts.sync_notion_index_v2 --loop
--interval-hours 36`. Each cycle:

1. Build the Notion HTTP provider and Elasticsearch transport from environment
   settings.
2. Read the current v2 child snapshot for the owner/database scope.
3. Fetch the current Notion page set, including page edit metadata and blocks.
4. Run `sync_private_notion_index` with `chunking_version=parent-child-v1`,
   `index_version=v2`, and `private_notion_chunks_v2` as the write target.
5. Embed only changed child chunks and write parent plus child documents.
6. Delete stale page documents only after the new batch has been accepted.
7. Verify the v2 scope: every child has a parent, every child has a vector, all
   documents carry the expected owner/database/index/chunking scope, and the
   observed parent/child totals match the newly planned totals. The verifier
   retries briefly to account for Elasticsearch near-real-time refresh.
8. Emit aggregate counts only: fetched, created, updated, skipped, deleted,
   indexed, parent, and child counts. Never log Notion content or credentials.

The production alias remains untouched. The existing retrieval path continues to
read `private_notion_chunks_current`, which already points to the v2 production
index.

## Failure handling

- Invalid owner, database, credentials, URL, or interval fails before any write.
- Notion, snapshot, embedding, bulk, delete, or verification errors fail the
  current cycle and return a non-zero status in `--once` mode.
- A loop logs the failure and continues after the next interval; it does not
  delete or reset the existing index on failure.
- Page updates use write-then-delete ordering. A failed bulk write leaves the
  previous page documents available. Delete-only operations are still used for
  deleted or empty pages and are checked for Elasticsearch failures.
- Verification failures are reported as failed even if Elasticsearch accepted
  the bulk request, so an operator can rerun `--once` after recovery.

## Configuration

The service reuses the existing environment variables:

- `OWNER_ID` (default `1`)
- `NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID`
- `NOTION_TOKEN`
- `ELASTICSEARCH_URL`
- `ELASTICSEARCH_API_KEY`
- `EMBEDDING_PROVIDER`

The service adds `NOTION_SYNC_INTERVAL_HOURS` with a production Compose default
of `36`. In the Compose profile, `ELASTICSEARCH_SYNC_URL` defaults to the
container-network address `http://elasticsearch:9200`, so a host-local
`ELASTICSEARCH_URL` cannot accidentally point the sync container at its own
localhost. The CLI accepts an explicit `--interval-hours` for testing and
rejects values outside `[24, 48]`.

## Verification

Automated tests cover:

- interval validation and CLI mode parsing;
- unchanged pages causing no writer call;
- changed pages passing only new parent/child documents and embeddings;
- deleted pages causing scoped cleanup;
- Notion, snapshot, embedding, write, and verification failures being reported;
- write-then-delete ordering and protection against a failed bulk request;
- aggregate output without page content.

The closed-loop acceptance also runs the Agent test suite, type checks, Harness
checks, shell syntax checks, and `git diff --check`. A configured environment can
use `python -m scripts.sync_notion_index_v2 --once` as the production-path smoke
test without modifying the alias.
