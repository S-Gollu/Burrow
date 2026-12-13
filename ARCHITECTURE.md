# Architecture

Burrow has one application backend. Retrieval, ranking, provenance checks and persistence share a transaction boundary at the completed graph save. Language model serving runs in a separate process so the research workspace can operate while the model is offline.

```mermaid
flowchart LR
    Web[React and React Flow] -->|HTTPS and authenticated SSE| API[FastAPI research workspace]
    Web -->|Email sign-in| Auth[Supabase Auth]
    API -->|Verify access token| Auth
    API --> Search[Wikipedia or Exa]
    API --> Rank[PyTorch MiniLM or lexical ranking]
    Rank --> DB[(PostgreSQL and pgvector)]
    API --> DB
    API -->|OpenAI-compatible JSON schema| Local[vLLM on Metal or CUDA]
    API -->|Optional personal research provider| ARC[Virginia Tech ARC]
    API -. optional hosted fallback .-> Hosted[OpenAI]
    Mon[Prometheus] -->|Scrape| API
    Mon -. private targets .-> Local
    Monitor[Grafana] --> Mon
```

## From question to graph

1. The browser submits a topic or an expansion and a request ID. FastAPI checks identity, ownership, depth, concurrency and the daily allowance. It returns a run ID and a session ID.
2. The pipeline derives a bounded search query from the topic or selected concept. A 24-hour owner-scoped cache reuses passages for an exact normalized query and provider. Retrieval requests up to six documents. Source URLs must be HTTPS and every saved citation identifies both its URL and exact quoted text.
3. MiniLM produces 384-dimensional embeddings with attention-masked mean pooling and L2 normalization. A bounded process cache reuses text vectors. PostgreSQL reuses revision-keyed passage vectors and orders the retrieved candidates by cosine distance. The lightweight local path uses token overlap when weights are absent.
4. In model mode, FastAPI numbers source sentences, sends them as untrusted input and validates structured output against known identifiers. The local model selects a sentence, and the server copies that sentence into the explanation. The VT ARC provider also selects a verbatim sentence. The OpenAI provider may paraphrase. The model can propose a label and relationship, so a valid citation alone does not establish that those claims follow from the text. The inspector exposes the original passage for review.
5. The pipeline merges exact concept matches and, with embeddings enabled, merges labels at cosine similarity of at least 0.94. It emits graph previews and then saves a validated revision. The curated Webb collection uses the same graph validator and storage path in the full app.

## Optional local branch ranking

The CPU training script exports a checkpoint for the backend and a separate JSON report for the browser. The browser loads that report on demand. The default API needs neither PyTorch nor the checkpoint.

With `BURROW_BRANCH_MODEL` set, the private API (file storage or Supabase) loads the checkpoint at startup and checks the feature order and MiniLM revision. The first search uses MiniLM. On expansion the WikiQA model scores each candidate title and passage using the original question and selected label. The previous synthetic model also used the first cited passage. The pipeline then applies concept merging and citation checks and adds at most three new concepts.

The development launcher detects the local WikiQA checkpoint and MiniLM. Guests and signed-in users share the CPU models. Guest queries always use Wikipedia and excerpts. Signed-in users can use their configured inference provider for the initial map. Ranked expansions use the ordered source excerpts directly, preserving the learned order and avoiding an extra inference request. Public and paid configurations reject a branch checkpoint.

Only the file-backed workspace exposes the comparison and WikiQA routes. The local comparison endpoint requires the workspace token and accepts 2–30 candidates to cover the largest WikiQA lists. It returns a permutation per ranker and saves no map. Only the local WikiQA workspace serves test examples from `.burrow/data/wikiqa-test.json`. The web build includes aggregate WikiQA metrics and the existing transfer examples. The retrieved corpus, model weights and question-level WikiQA files stay outside Git.

## Ownership and recovery

In Supabase mode, FastAPI verifies the bearer token with Auth. Each database transaction selects `burrow_api` and sets transaction-local identity. The private `burrow` schema enforces row-level security and foreign keys across sessions, nodes, edges, passages and citations. A revision check prevents overlapping graph and sharing edits from silently overwriting each other. A share token grants read access to one map, travels in the URL fragment, and is sent to the API in a header. Revocation prevents subsequent reads. A reader can retain content already delivered.

In Supabase mode, guests use a separate browser-held random token to run and expand maps with Wikipedia excerpts. The API holds those maps in memory for 24 hours after their latest update. Saving requires a verified account and the original guest token. The API copies the validated graph into the account's library with a deterministic save ID so a retry reopens the same saved map. Local standalone mode uses its own browser-held token and atomic file snapshots.

Use one API worker with either store. SSE progress and event replay are process-local and retained for ten minutes after completion. The browser reconnects with `Last-Event-ID`. Saved research is durable across API restarts. A restart clears guest maps and interrupts unfinished runs. Cancellation stops the application task. Upstream providers can already have processed the request.

## Limits and operational signals

| Control | Current setting |
| --- | --- |
| Active research | One run per owner, four globally |
| Daily research reservations | 40 per owner, 6 per observed guest address, 200 across the application |
| HTTP requests | 180 per minute per observed client address, per API process |
| Graph and model bounds | 40 nodes, expansion through depth 3, 800 output tokens per model call |
| Deadlines | 100 seconds per run, 50 seconds per inference attempt |
| Fallback | Local model, optional authorized hosted model, then source excerpts |

A search outage produces a visible failure if cached evidence is unavailable. Telemetry includes HTTP status and response-header latency, full research time, active work, cache results, provider failures and token counts. Configured unit prices produce token-cost estimates. Prometheus scrapes a token-protected API endpoint. Optional private vLLM and DCGM targets supply inference and GPU metrics. Short-query retrieval, a single API worker and bounded contexts keep the initial system inspectable. Multi-worker event replay, general semantic reuse of entire research results and provider billing reconciliation remain future work. [Monitoring configuration](infra/monitoring/)
