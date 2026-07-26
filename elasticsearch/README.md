# Local Elasticsearch

This profile is opt-in so the default fixture-backed development stack does
not require a running Elasticsearch node.

```bash
docker compose --profile es build elasticsearch
docker compose --profile es up -d elasticsearch
curl http://localhost:9200/_cluster/health
```

The image installs the version-matched IK analyzer plugin during the build.
The Stage 13 private index mapping must use `ik_max_word` and `ik_smart`; do
not apply the mapping until the node reports that the analyzers are available.

After the ES node is healthy, bootstrap the fixed private index and alias:

```bash
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/bootstrap-private-index.sh --dry-run
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/bootstrap-private-index.sh
```

The script is intentionally fixed to `private_notion_chunks_v1` and
`private_notion_chunks_current`. It validates an existing mapping and alias
instead of replacing them. Keep `ELASTICSEARCH_API_KEY` outside the repository.

The Parent-Child rollout is staged in a separate physical index. Validate or
create it without changing the production alias:

```bash
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/bootstrap-private-index-v2.sh --dry-run
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/bootstrap-private-index-v2.sh
```

The v2 bootstrap only validates `private_notion_chunks_v2`; alias switching is
performed only after the full rebuild, hydration, isolation and A/B checks.
The current local runtime has completed that rollout: the production alias now
points to v2, while v1 remains available for rollback.

To rebuild one owner/database scope into the isolated v2 target, provide the
Notion token and database ID through the environment. The default command
refuses a non-empty target; `--reset-target` is required for an explicit,
scope-limited rebuild. It never changes the production alias:

```bash
ELASTICSEARCH_URL=http://localhost:9200 \
NOTION_TOKEN="$NOTION_TOKEN" \
NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID="$NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID" \
bash ./elasticsearch/rebuild-private-index-v2.sh --dry-run

ELASTICSEARCH_URL=http://localhost:9200 \
NOTION_TOKEN="$NOTION_TOKEN" \
NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID="$NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID" \
bash ./elasticsearch/rebuild-private-index-v2.sh
```

Only after structural, hydration, isolation and A/B checks pass should the
fixed alias be changed. The command is atomic and retains the old index for
rollback:

```bash
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/switch-private-index-alias.sh --target v2

ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/switch-private-index-alias.sh --target v1
```

For a local Agent process, set `ELASTICSEARCH_ENABLED=true`,
`ELASTICSEARCH_URL=http://localhost:9200`, and
`ELASTICSEARCH_INDEX_ALIAS=private_notion_chunks_current` together with
`ELASTICSEARCH_INDEX_VERSION=v2`. Keep production security enabled and provide
`ELASTICSEARCH_API_KEY` outside the repository.
