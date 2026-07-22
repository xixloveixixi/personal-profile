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

For a local Agent process, set `ELASTICSEARCH_ENABLED=true`,
`ELASTICSEARCH_URL=http://localhost:9200`, and
`ELASTICSEARCH_INDEX_ALIAS=private_notion_chunks_current`. Keep production
security enabled and provide `ELASTICSEARCH_API_KEY` outside the repository.
