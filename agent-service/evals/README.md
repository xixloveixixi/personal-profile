# Stage 13 Interview Review Eval

This is a fixed, offline regression set for the frozen interview-review
boundary: retrieve private evidence first, then apply `questionType` before
personal evidence can enter the allowlist or citations.

The fixture covers these scenarios:

- `project_experience`: a Notion hit is usable personal evidence.
- `internship_experience`: a resume hit is usable personal evidence.
- `general_technical`: Notion and resume both hit, but personal evidence is
  discarded and only `answer:`/`ai_general` citations are allowed.
- `mixed`: both personal sources hit and are retained.
- `candidate_pool`: oversized Notion/resume results are deduplicated and capped
  before citations are built.
- `no_match`: retrieval is available but returns no private evidence.
- `unavailable`: private retrieval is unavailable and the result is explicit.

The runner uses the real `analyze_interview_review` orchestration and its
server-owned citation allowlist. Its embedding provider, Notion retriever,
resume retriever, and review LLM are deterministic fakes. It never contacts
Notion, Elasticsearch, Supabase, an embedding service, or an LLM, and it does
not require a real secret.

Run from `agent-service/`:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest -v tests/test_interview_review_eval.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python evals/run_interview_review_eval.py
```

The runner prints stable JSON containing `caseCount`, `passed`, `failed`,
`passRate`, a `quality` section, redacted trace counters, and `failures`. The
`quality` section only includes cases with an explicit offline `relevant`
annotation. It reports candidate `Recall@3`, candidate `MRR`, final personal
citation precision, and unsupported citation rate. A failed assertion includes
its case, path, expected value, actual value, and message. The process exits with
status `1` when a fixture or case fails.

An annotated case uses synthetic, server-owned source keys:

```json
"relevant": {
  "notion": ["notion:page-project:0"],
  "resume": ["resume:resume-v1:0"]
}
```

Cases without `relevant` are still regression cases, but are excluded from the
quality aggregate. This is intentional for general technical questions and
unavailable/no-match scenarios where personal evidence is not expected.

The fixture contains synthetic questions and synthetic source snippets only.
Do not add uploaded interview files, resume full text, Notion exports, access
tokens, API keys, or other sensitive material. The eval intentionally stores
only the minimum fake metadata needed to verify citation keys and retrieval
status.

## Real Notion Parent-Child Shadow Eval

The parent-child evaluation uses the current real Notion pages, rebuilds an
unaliased `private_notion_chunks_v1_eval` char-v1 baseline, and compares it with
the current `private_notion_chunks_v2` physical index. Its query plan is
metadata-driven and contains no private page text. Queries are created in
memory from page titles and heading paths so the same probes run against v1
and v2; the report never writes those queries, page URLs, source bodies, or
tokens.

Bootstrap the isolated baseline index first. It must not have an alias:

```sh
ELASTICSEARCH_URL=http://localhost:9200 \
  bash ../elasticsearch/bootstrap-private-index-v1-eval.sh
```

Run only with an explicit real mode and reset confirmation. Use a path outside
the repository for the report:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python \
  evals/run_notion_parent_child_real_eval.py \
  --mode real \
  --owner-id 1 \
  --database-env NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID \
  --reset-v1-eval \
  --output /private/tmp/notion-parent-child-eval.json
```

The command checks that the current alias points only to v2, verifies both
mapping contracts and that the v1 eval index has no alias, confirms the current
v2 scope matches the freshly fetched Notion corpus, rebuilds only the v1 eval
scope, and runs paired Recall/MRR/nDCG probes. It exits non-zero unless the
evaluation gate is eligible. It never changes `private_notion_chunks_current`
or resets v2; alias switching is a separate release step.
