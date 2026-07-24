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
`passRate`, redacted trace counters, and `failures`. A failed assertion includes its case, path,
expected value, actual value, and message. The process exits with status `1`
when a fixture or case fails.

The fixture contains synthetic questions and synthetic source snippets only.
Do not add uploaded interview files, resume full text, Notion exports, access
tokens, API keys, or other sensitive material. The eval intentionally stores
only the minimum fake metadata needed to verify citation keys and retrieval
status.
