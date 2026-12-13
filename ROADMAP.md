# Roadmap

## Local milestone · December 12, 2026

| Area | Implemented and exercised | Remaining evidence |
| --- | --- | --- |
| Branch ranking | Local expansions use a PyTorch model trained on 8,275 human WikiQA judgments. [Measurements](BENCHMARKS.md#branch-ranking) compare the prior synthetic model, MiniLM and keyword search on 237 WikiQA questions, 20 synthetic questions and 8 Webb questions. The local workspace supports edited questions and inspecting errors. | Collect independent judgments on real Burrow expansion candidates. Measure cross-article ranking, abstention and the effect of each feature before changing the main workspace. |
| Research product | Introduction page, **New burrow** prompt entry, progress streaming, expandable React Flow map, evidence view, and **Past holes** for reopening saved maps. The canvas groups concepts by branch and focuses on the expanded branch. Field notes list all relationships for the selected concept. The Supabase workspace supports temporary guest maps, saving after sign-in and revocable read-only sharing. | Public URL acceptance on desktop and mobile. |
| Research quality | Free Wikipedia retrieval, lexical and MiniLM ranking, cached passages, semantic concept merging, structured inference and a source-excerpt fallback. A live plate tectonics query produced four model-selected source sentences. Expansion persisted five nodes with verified verbatim evidence. | Audit label and edge support on held-out topics. |
| Identity and storage | Supabase local magic-link delivery, verified identity, PostgreSQL persistence, schema migrations and private ownership. Isolated DB tests exercise pgvector, access isolation and revision conflicts. | Hosted project provisioned at a quoted $0/month. Both migrations applied and all nine tables checked for row-level security and lack of direct browser-role access. Local API connects to hosted Postgres using the session pooler, hostname-verified TLS and a scoped login. Hosted Auth settings responded successfully. A real sign-in and restore rehearsal are pending. |
| ML serving | The restarted local Metal server exposed the pinned 4-bit Qwen model, concurrency 1 and 4 results, reproducible workloads and a separate pinned CUDA configuration. Virginia Tech ARC returned three findings from `gpt-oss-120b` over the campus VPN and all evidence matched the NASA fixture. | Validate CUDA startup, quality, memory and cost on an authorized GPU. Exa and OpenAI also need live verification. |
| Operations | API and web container images built. Local Compose stack started with Grafana and Prometheus, and Prometheus successfully scraped the API. CPU CI workflow defined. Six API tests and one isolated PostgreSQL integration test passed. The production npm audit reported zero known vulnerabilities. | Verify the production reverse proxy, private GPU scrape and operational alerts. |

## Launch sequence

1. **Broaden acceptance.** Repeat the live workflow across several domains and manually assess whether the source also supports the label and relationship. Record weak examples and validate recovery from model downtime.
2. **Shareable portfolio.** The reviewed repository is public and pushes trigger GitHub Actions. Publish the static demo if a verified zero-charge hosting option is approved. Include a tour that starts at the mirror, opens the evidence and expands into the engineering tradeoff. The interactive demo is available locally at `/demo`.
3. **Public research workspace.** Connect the provisioned Supabase project to an HTTPS CPU API, configure exact redirect origins and set the Vercel build settings. Run cross-account, revocation, SSE reconnect and quota checks against the deployed application. Keep commercial access disabled until the owner approves a budget and confirms provider-side limits.
4. **NVIDIA evidence.** Start with a compatible lab or already-allocated GPU. If none is available, obtain separate budget approval for one bounded on-demand session. Run at fixed concurrency, save results, verify shutdown and remove chargeable leftovers according to the approved plan. The public CPU API can continue serving research independently.

## Release status

The source code, documentation and benchmark artifacts are public in [S-Gollu/Burrow](https://github.com/S-Gollu/Burrow). The [CI history](https://github.com/S-Gollu/Burrow/actions/workflows/ci.yml) records checks for each push. The public website, deployed AWS backend and hosted-provider comparison remain pending. No paid provider requests or billable cloud resources were used during local development.
