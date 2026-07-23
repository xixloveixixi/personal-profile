# Interview Review Historical Memory Context Injection

> Status: design approved by the user; implementation pending.

## 1. Goal and Scope

The private interview review analyzer already retrieves current-review evidence from Notion and the resume, and the memory subsystem already provides Elasticsearch retrieval with a MySQL fallback. This closure connects that retriever to the real `analyze_interview_review` runtime path so the next interview review can consume the current owner's historical memory.

This closure does not add tables, migrations, public endpoints, frontend UI, benchmark infrastructure, automatic learning-plan writes, or new memory write/correction/outbox semantics. It only changes the Agent-side internal analyze context and its tests.

## 2. Runtime Architecture

Add a small Agent-side factory following the existing Notion retriever factory pattern:

```text
analyze_interview_review
  -> build interview memory retriever from Settings
  -> retrieve current-review context per question
  -> ES hit: use ES facts
  -> ES no_match: keep no_match, do not call MySQL
  -> ES unavailable: call Go internal MySQL fallback
  -> pass bounded historical facts to InterviewReviewLLMContext
```

The factory uses existing settings only:

- when Elasticsearch is enabled and configured, construct `HttpxElasticsearchTransport` and `InterviewMemoryRetriever`, injecting `MySQLMemoryFallbackClient`;
- when Elasticsearch is disabled or unconfigured, use the MySQL fallback client directly so local runtime can still consume MySQL history;
- if the fallback configuration is invalid, the analyzer records `unavailable` for historical memory and continues the review without historical facts.

`MySQLMemoryFallbackClient` may accept an optional local `query_embedding` argument for protocol compatibility, but it must never send that embedding to the Go endpoint. The fallback HTTP contract remains lexical-only.

The analyzer receives an injectable memory retriever parameter for deterministic tests. Production construction happens only in the analyzer default path; no caller passes MySQL credentials or event history into the Agent.

## 3. Retrieval and Context Contract

For each question, reuse the existing query and query embedding. Request at most three historical facts per question, then deduplicate by stable `documentId` and cap the complete review context at twelve facts.

Each historical fact exposed to the model contains only:

- `documentId`
- `subjectType`
- `canonicalFingerprint`
- `topicKey`
- `title`
- `observation`
- `status`
- `createdAt`

The internal `InterviewReviewQuestionContext` gains `historicalMemory` and `historicalMemoryStatus`. The serialized LLM context includes per-question `historicalMemory` plus a deduplicated top-level `history.memoryFacts` list.

Historical memory is context, not current-review evidence:

- it is not added to `allowedCitationKeys`;
- it cannot appear in `InterviewAnalysisCitation`;
- `memoryCandidates` evidence must still cite only the current question's answer, resume, Notion, or `ai_general` source;
- the prompt explicitly permits historical facts only for progress, persistent-problem, trend, and feedback reasoning.

No historical fact contains answer text, resume text, Notion正文, evidence quote, correction payload, prompt content, or service credentials.

## 4. Status and Failure Semantics

Historical retrieval has three states per question:

- `hit`: one or more valid current facts were retrieved;
- `no_match`: the retriever was available and found no matching fact;
- `unavailable`: ES, MySQL fallback, response validation, or factory configuration failed.

An unavailable historical retriever does not fail the whole analysis and is never converted to `no_match`. The model receives the status and an empty fact list, so it must state when there is no reliable historical baseline. Existing Notion/resume `retrievalStatus`, citation allowlist, `knowledgeStatus`, and memory write validation remain unchanged.

## 5. Testing and Online Acceptance

Agent unit tests cover:

- factory selection for ES-enabled, ES-disabled, and invalid fallback configuration;
- ES hit, ES no_match, ES failure followed by MySQL hit, and MySQL unavailable;
- per-question fact limits, review-wide deduplication, and owner/status validation;
- serialized historical context and the prohibition on using historical IDs as current candidate evidence;
- compatibility with existing analyzer tests through injected fake retrievers.

Online acceptance uses a unique temporary MySQL memory event and the real Go internal endpoint:

1. call the real Agent analyze path and verify the historical fact reaches the LLM context;
2. verify a legal no-match context contains no facts;
3. make ES unavailable and verify MySQL fallback reaches the context;
4. make the fallback unavailable and verify the analysis completes with `unavailable` historical status and no leaked public-index result;
5. delete all temporary events, corrections, outbox rows, and ES documents, then verify zero residue.

Required checks remain:

```text
GOCACHE=/tmp/personal-profile-go-cache go test ./...
GOCACHE=/tmp/personal-profile-go-cache go vet ./...
agent-service/.venv/bin/python -m unittest discover -s tests -p 'test*.py'
npm run harness:check
git diff --check
```

## 6. File Boundaries

Expected implementation files:

- `agent-service/app/services/interview_memory_retriever_factory.py`
- `agent-service/app/services/interview_memory_index.py`
- `agent-service/app/services/interview_analyzer.py`
- `agent-service/app/services/interview_review_llm.py`
- focused tests for the factory, analyzer, and LLM context
- `docs/dev-harness/progress-log.md` after acceptance

No schema or migration file changes are expected.

## 7. Non-goals and Follow-up Boundary

This closure does not implement the admin memory timeline, a three-review browser flow, retrieval quality benchmarks, or automatic training-action application. Those remain separate closures after the analyzer can reliably consume historical facts.
