# Burrow

Burrow turns a research question into an expandable map. Select a concept to read its explanation, inspect the passage it cites, or follow that concept into another search. Try a question as a guest, then sign in to keep the map in your private library and share it with a revocable read-only link.

![Burrow showing the Webb observatory map and its cited field notes](docs/workspace.png)

## Start locally

Use Python 3.12 and Node.js 24 with npm. Run these commands from the repository root.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r apps/api/requirements.lock
npm ci
scripts/dev.sh
```

Open [Burrow](http://127.0.0.1:5173). Choose **Ready to burrow?** and enter a topic such as “plate tectonics.” Use **New burrow** to start another question and **Past holes** to reopen saved maps. The default uses public Wikipedia search and source excerpts. Live search requires internet access. Research history stays in `.burrow/state` and this browser holds the local workspace token. Clearing browser storage loses access to that guest library. API health is at [port 8000](http://127.0.0.1:8000/api/health).

For a two-minute walkthrough, open [the Webb demo](http://127.0.0.1:5173/demo). Select **Segmented mirror**, inspect **Evidence**, then **Expand concept**. Use **List** for keyboard navigation or a narrow screen. The demo uses bundled NASA passages and runs entirely in the frontend. In the full workspace, enter “Webb” through **New burrow** to try saving, reopening and sharing. Links created on localhost work only for readers who can reach that same server. The Cosmic Cliffs image is credited to NASA, ESA, CSA and STScI. [Image and science background](https://images.nasa.gov/details/carina_nebula)

## Compare branch rankers

Choose **Compare branch rankers** on the home page to inspect the saved results. Switch between held-out topics and Webb passages, filter to **Burrow misses only**, or select a branch to read its text and compare all three ranks. This view works without model weights.

To train and rerank locally, use the Python and npm setup above. Run `scripts/setup-embeddings.sh` once if PyTorch and the pinned MiniLM weights are missing. With those in place, the experiment runs offline on CPU.

```sh
HF_HUB_OFFLINE=1 PYTHONPATH=apps/api .venv/bin/python benchmarks/train_branches.py
scripts/dev-ranker.sh
```

Open [Branch rankings](http://127.0.0.1:5177/?view=rankers) and choose **Edit question** to try your own wording against the same candidates. Edited questions have no relevance labels. The comparison uses local data and the local API on port 8027. This separate workspace skips hosted credentials and stores maps under `.burrow/ranker-state`. Outside the comparison page, starting live research still sends search terms to Wikipedia. Expanding a live map uses the trained ranker to select up to three new concepts. The bundled Webb demo follows its fixed graph.

See [the experiment and limitations](BENCHMARKS.md#branch-ranking) and [the dataset](benchmarks/branches.json).

## Add semantic ranking and local inference

`scripts/setup-embeddings.sh` installs PyTorch and downloads the pinned MiniLM weights. Restart `scripts/dev.sh` to enable semantic ranking automatically. Lexical ranking is available on a plain CPU installation.

The backend uses PyTorch to embed the question and retrieved passages with MiniLM. Burrow ranks passages by cosine similarity and uses the same embeddings to spot near-duplicate concept labels during expansion. The Supabase guest flow uses word overlap for ranking and cited Wikipedia excerpts for the map.

On an Apple Silicon Mac with a compatible macOS 15+ runtime, run `scripts/setup-metal.sh` once to install the separate vLLM environment and pinned 4-bit Qwen weights. Then run the following in separate terminals, stopping the initial dev server first.

```sh
scripts/serve-metal.sh
```

```sh
BURROW_INFERENCE=vllm scripts/dev.sh
```

The inference endpoint listens on loopback port 8001. Concept details identify the method used. If inference fails, research can finish with cited source excerpts. Commercial adapters require separate cost authorization, authenticated storage, server-side keys and an explicit configuration change. [Configuration reference](.env.example)

## Use Virginia Tech ARC for model inference

VT students can use the university-subsidized ARC model service for individual research. In the ARC portal, open your profile settings, choose **Account**, and generate a personal API key. Store it on the backend in the project root’s Git-ignored `.env`. [ARC access and usage limits](https://docs.arc.vt.edu/ai/011_llm_api_arc_vt_edu.html)

```dotenv
BURROW_INFERENCE=vt_arc
VT_ARC_API_KEY=replace_with_your_personal_key
BURROW_ALLOW_PAID=0
```

Connect to the VT Campus VPN if ARC returns HTTP 403 with a VPN requirement. Restart the local app with `scripts/dev.sh` and create a non-Webb topic. Burrow sends the question and candidate source sentences to ARC’s HTTPS API. It defaults to `gpt-oss-120b` and supports a `VT_ARC_MODEL` override. A successful model selection appears as **VT ARC · Model-selected passage** in the inspector. If the service is busy or returns invalid evidence, the pipeline falls back to cited excerpts. Keep the personal key in server-only settings. The bundled public demo runs without calling ARC.

## Use Supabase Auth and PostgreSQL locally

With a local Docker engine running, install the npm dependencies above, then run the following. The project-pinned Supabase CLI starts Auth, PostgreSQL and the local mail inbox. On an existing stack, the migration command applies pending migrations.

```sh
npx supabase start --exclude realtime,storage-api,imgproxy,postgres-meta,studio,edge-runtime,logflare,vector,supavisor
npx supabase migration up --local
.venv/bin/python scripts/dev-supabase.py
```

Stop an existing native Burrow web/API process before starting the authenticated one. Start a guest map, choose **Sign in to save**, then open the link from [Mailpit](http://127.0.0.1:54324) in the browser where you ran the prompt. Guest maps use Wikipedia excerpts and stay available for 24 hours or until the API restarts. The launcher takes public and server-only settings from local CLI status. The local development credentials and Mailpit are intended for loopback use. `PYTHONPATH=apps/api .venv/bin/python scripts/check-local-auth.py` checks local email verification, API identity and persistence. [Schema and migrations](supabase/migrations/)

## Containers and monitoring

```sh
python3 scripts/init-monitoring.py
docker compose --profile monitoring up -d --build --wait
```

Open [the containerized app](http://127.0.0.1:8080), [Prometheus](http://127.0.0.1:9090) or the [Grafana research dashboard](http://127.0.0.1:3000/d/burrow-research). Grafana's local admin password is in `.burrow/monitoring/grafana-password`. When running alongside the native API, prefix the Compose command with `BURROW_API_PORT=8010`. The default container uses source excerpts and a named data volume. `docker compose --profile monitoring down` stops it and retains the volumes. [Deployment guide](infra/DEPLOYMENT.md)

## Development checks

```sh
.venv/bin/ruff check apps/api benchmarks scripts
.venv/bin/ruff format --check apps/api benchmarks scripts
.venv/bin/pytest -q
npm run lint
npm run build
npx playwright install chromium
npm test
```

For the isolated PostgreSQL/pgvector integration test, also install `pgserver==0.1.4` in `.venv`. Playwright starts the test servers or reuses the local servers outside CI. On macOS it can use an installed Chrome through `BURROW_CHROME`. The GitHub Actions workflow runs CPU checks, fixture synchronization, browser tests, npm auditing and Docker smoke tests. [CI workflow](.github/workflows/ci.yml)

## Project guide

| Location | Contents |
| --- | --- |
| [apps/web](apps/web/) | React workspace, graph, evidence inspector and browser tests |
| [apps/api](apps/api/) | FastAPI, research pipeline, embeddings, stores and tests |
| [benchmarks](benchmarks/) | Labelled inputs, runners and raw measurements |
| [infra](infra/) | Deployment notes, CUDA Compose, monitoring and web proxy |
| [Architecture](ARCHITECTURE.md) | Request lifecycle, evidence, ownership and failure handling |
| [Benchmarks](BENCHMARKS.md) | Retrieval and Apple GPU measurements and their limits |
| [Roadmap](ROADMAP.md) | Verified milestones and public launch dependencies |
