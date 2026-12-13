# Burrow

[![Burrow CI](https://github.com/S-Gollu/Burrow/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/S-Gollu/Burrow/actions/workflows/ci.yml)

**[Try the demo](https://burrow-research.vercel.app) · [Compare rankers](https://burrow-research.vercel.app/?view=rankers) · [Watch the 44-second walkthrough](https://burrow-research.vercel.app/walkthrough.webm)**

Burrow turns a research question into an expandable map of cited concepts. Select a branch to inspect its source or search deeper. In the local ML workspace, a **PyTorch reranker** scores new evidence against the original question and the selected concept, then Burrow adds up to three new branches.

On 237 held-out WikiQA questions, Burrow ranked a correct answer first **67.9%** of the time, **8.0 percentage points above MiniLM**. The model trains on CPU and runs locally without an LLM API key.

[Model code](apps/api/burrow/branches.py) · [Training pipeline](benchmarks/train_wikiqa.py) · [Evaluation dashboard](docs/training.png) · [Benchmark methodology](BENCHMARKS.md#branch-ranking) · [Run locally](#start-locally)

## Ranking results

Each question in the filtered [WikiQA](https://aclanthology.org/D15-1237/) test set has both relevant and irrelevant sentences from one Wikipedia article. All four methods rank the same candidates using **2,341 human judgments** for evaluation.

| Ranker | Correct first | Top-1 accuracy | Recall@3 | nDCG@3 |
| --- | ---: | ---: | ---: | ---: |
| **Burrow · PyTorch** | **161/237** | **67.9%** | **88.8%** | **0.801** |
| MiniLM cosine similarity | 142/237 | 59.9% | 85.0% | 0.753 |
| Earlier model trained on synthetic examples | 121/237 | 51.1% | 79.9% | 0.682 |
| Keyword overlap | 65/237 | 27.4% | 55.1% | 0.436 |

Burrow returned a correct first result on **19 more questions** than MiniLM. Resampling whole articles 10,000 times gave a 95% bootstrap interval of **+2.9 to +13.2 percentage points** for the difference. [Saved metrics and loss history](apps/web/src/wikiqa-results.json)

**Does that improvement carry over to choosing a branch?** The evidence is mixed. On 20 synthetic branch questions, the new model picked a useful branch first 14 times and the earlier model did so 17 times. Both scored 7/8 on the Webb passages, where MiniLM scored 8/8. The next evaluation needs human judgments on branches drawn from different articles.

## How the model works

1. **Prepare the data.** The [WikiQA loader](benchmarks/wikiqa.py) keeps the official split assignments, filters for questions with both labels and removes overlap across splits. The training set contains 8,275 judgments across 830 questions. Validation uses 120 separate questions.
2. **Represent each candidate.** [Frozen MiniLM](apps/api/burrow/ranking.py) produces 384-dimensional embeddings. Eight features combine semantic similarity, word overlap, question coverage, passage length and a cue for numerical answers.
3. **Learn the ordering.** A [160-parameter PyTorch network](apps/api/burrow/branches.py) maps eight inputs through 16 hidden units to one score. Training compares a relevant sentence with an irrelevant one from the same question. AdamW minimizes pairwise logistic loss over 8,643 pairs. Validation loss selected epoch 33 of 53.
4. **Expand the map.** The [FastAPI pipeline](apps/api/burrow/pipeline.py) retrieves Wikipedia passages, applies the saved ranker on expansion, merges duplicate concepts and validates quotes against their sources. React, TypeScript and React Flow display the resulting graph and evidence.

<details>
<summary>View the training curve and side-by-side evaluation</summary>

![Burrow dashboard comparing four rankers and plotting training and validation loss with epoch 33 selected](docs/training.png)

</details>

## Explore the research map

The public demo runs in your browser with a curated graph and saved benchmark results. [Start the private workspace](#start-locally) to research a new topic or save maps.

In the bundled Webb demo, expanding **Segmented mirror** reveals two branches about materials. The evidence panel links back to NASA. The [local ranking workspace](#compare-branch-rankers) runs the trained model on live expansions.

![Webb map with the segmented mirror expanded into gold coating and beryllium alongside NASA evidence](docs/workspace.png)

## Start locally

Use Python 3.12 and Node.js 24 with npm. Run these commands from the repository root. The default workspace runs without model downloads, API keys or a GPU.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r apps/api/requirements.lock
npm ci
scripts/dev.sh
```

Open [Burrow](http://127.0.0.1:5173). Choose **Ready to burrow?** and enter a topic such as “plate tectonics.” Use **New burrow** to start another question and **Past holes** to reopen saved maps. The default uses public Wikipedia search and source excerpts. Live search requires internet access. Research history stays in `.burrow/state` and this browser holds the local workspace token. Clearing browser storage loses access to that guest library. API health is at [port 8000](http://127.0.0.1:8000/api/health).

For a two-minute walkthrough, open [the Webb demo](http://127.0.0.1:5173/demo). Select **Segmented mirror**, inspect **Evidence**, then **Expand concept**. Use **List** for keyboard navigation or a narrow screen. The demo uses bundled NASA passages and runs entirely in the frontend. In the full workspace, enter “Webb” through **New burrow** to try saving, reopening and sharing. Links created on localhost work only for readers who can reach that same server. The Cosmic Cliffs image is credited to NASA, ESA, CSA and STScI. [Image and science background](https://images.nasa.gov/details/carina_nebula)

## Compare branch rankers

Choose **Compare branch rankers** to see the human-judged WikiQA results alongside the synthetic and Webb transfer checks. The saved report includes aggregate scores for the previous model, MiniLM and keyword search. Individual WikiQA examples stay local to the research workspace.

Use the Python and npm setup above. Run `scripts/setup-embeddings.sh` once if PyTorch and the pinned MiniLM weights are missing. Download the [Microsoft Research WikiQA corpus](https://www.microsoft.com/en-us/download/details.aspx?id=52419) once for local research and read the included LICENSE.pdf. The trainer verifies the archive checksum.

```sh
curl -fsSL --max-time 90 --create-dirs -o .burrow/data/WikiQACorpus.zip https://download.microsoft.com/download/E/5/f/E5FCFCEE-7005-4814-853D-DAA7C66507E0/WikiQACorpus.zip
```

With the files cached, training runs offline on CPU. The first command recreates the old synthetic checkpoint for comparison and can be skipped if `.burrow/models/branch-ranker.pt` exists. The second trains a fresh network solely on human judgments.

```sh
HF_HUB_OFFLINE=1 PYTHONPATH=apps/api .venv/bin/python benchmarks/train_branches.py
HF_HUB_OFFLINE=1 PYTHONPATH=apps/api .venv/bin/python benchmarks/train_wikiqa.py
scripts/dev-ranker.sh
```

Open [Branch rankings](http://127.0.0.1:5177/?view=rankers) and choose **Edit question** to try your own wording against the same candidates. Edited questions have no relevance labels. The comparison uses local data and the local API on port 8027. This separate workspace skips hosted credentials and stores maps under `.burrow/ranker-state`. Outside the comparison page, starting live research still sends search terms to Wikipedia. Expanding a live map uses the trained ranker to select up to three new concepts. The bundled Webb demo follows its fixed graph.

After training, `scripts/dev.sh` also detects MiniLM and `.burrow/models/wikiqa.pt` in the main private workspace. Guests and signed-in users can try it by expanding a non-Webb topic. Look for **Branch ranker · Source excerpt** on new concepts. The health endpoint reports `branch_ranking` as `wikiqa`. An initial signed-in search can still use the configured inference provider. Ranked expansions use the CPU model and cited excerpts. Run `BURROW_BRANCH_MODEL='' scripts/dev.sh` to disable the ranker. The Supabase workspace never serves the raw WikiQA test cases.

See [the experiment and limitations](BENCHMARKS.md#branch-ranking) and [the split preparation code](benchmarks/wikiqa.py).

With the local ranker workspace running and Playwright installed, run `BURROW_TEST_WIKIQA=1 npm test -- --grep "rerank local WikiQA"` to check live reranking on a narrow screen.

## Optional infrastructure

<details>
<summary>MiniLM and local language model serving with vLLM</summary>

### Add semantic ranking and local inference

`scripts/setup-embeddings.sh` installs PyTorch and downloads the pinned MiniLM weights. Restart `scripts/dev.sh` to enable semantic ranking automatically. Lexical ranking is available on a plain CPU installation.

The backend uses PyTorch to embed the question and retrieved passages with MiniLM. Burrow ranks passages by cosine similarity and uses the same embeddings to spot near-duplicate concept labels during expansion. Supabase guests use cited Wikipedia excerpts. They use word overlap by default and the local models when the trained checkpoint is available.

On an Apple Silicon Mac with a compatible macOS 15+ runtime, run `scripts/setup-metal.sh` once to install the separate vLLM environment and pinned 4-bit Qwen weights. Then run the following in separate terminals, stopping the initial dev server first.

```sh
scripts/serve-metal.sh
```

```sh
BURROW_INFERENCE=vllm scripts/dev.sh
```

The inference endpoint listens on loopback port 8001. Concept details identify the method used. If inference fails, research can finish with cited source excerpts. Commercial adapters require separate cost authorization, authenticated storage, server-side keys and an explicit configuration change. [Configuration reference](.env.example)

</details>

<details>
<summary>University inference through Virginia Tech ARC</summary>

### Use Virginia Tech ARC for model inference

VT students can use the university-subsidized ARC model service for individual research. In the ARC portal, open your profile settings, choose **Account**, and generate a personal API key. Store it on the backend in the project root’s Git-ignored `.env`. [ARC access and usage limits](https://docs.arc.vt.edu/ai/011_llm_api_arc_vt_edu.html)

```dotenv
BURROW_INFERENCE=vt_arc
VT_ARC_API_KEY=replace_with_your_personal_key
BURROW_ALLOW_PAID=0
```

Connect to the VT Campus VPN if ARC returns HTTP 403 with a VPN requirement. Restart the local app with `scripts/dev.sh` and create a non-Webb topic. Burrow sends the question and candidate source sentences to ARC’s HTTPS API. It defaults to `gpt-oss-120b` and supports a `VT_ARC_MODEL` override. A successful model selection appears as **VT ARC · Model-selected passage** in the inspector. If the service is busy or returns invalid evidence, the pipeline falls back to cited excerpts. Keep the personal key in server-only settings. The bundled public demo runs without calling ARC.

</details>

<details>
<summary>Supabase Auth, PostgreSQL and pgvector</summary>

### Use Supabase Auth and PostgreSQL locally

The authenticated workspace uses Supabase for email sign-in and PostgreSQL for private maps and revocable sharing. With embeddings enabled, [pgvector](apps/api/burrow/postgres.py) caches passage vectors by owner and model revision and sorts candidates by cosine distance.

With a local Docker engine running, install the npm dependencies above, then run the following. The project-pinned Supabase CLI starts Auth, PostgreSQL and the local mail inbox. On an existing stack, the migration command applies pending migrations.

```sh
npx supabase start --exclude realtime,storage-api,imgproxy,postgres-meta,studio,edge-runtime,logflare,vector,supavisor
npx supabase migration up --local
.venv/bin/python scripts/dev-supabase.py
```

Stop an existing native Burrow web/API process before starting the authenticated one. Start a guest map, choose **Sign in to save**, then open the link from [Mailpit](http://127.0.0.1:54324) in the browser where you ran the prompt. Guest maps use Wikipedia excerpts and stay available for 24 hours or until the API restarts. The launcher takes public and server-only settings from local CLI status. The local development credentials and Mailpit are intended for loopback use. `PYTHONPATH=apps/api .venv/bin/python scripts/check-local-auth.py` uses two local email accounts to verify guest saving, access isolation, persistence across an API restart, sharing and revocation. [Schema and migrations](supabase/migrations/)

</details>

<details>
<summary>Docker Compose, Prometheus and Grafana</summary>

### Containers and monitoring

```sh
python3 scripts/init-monitoring.py
docker compose --profile monitoring up -d --build --wait
```

Open [the containerized app](http://127.0.0.1:8080), [Prometheus](http://127.0.0.1:9090) or the [Grafana research dashboard](http://127.0.0.1:3000/d/burrow-research). Grafana's local admin password is in `.burrow/monitoring/grafana-password`. When running alongside the native API, prefix the Compose command with `BURROW_API_PORT=8010`. The default container uses source excerpts and a named data volume. `docker compose --profile monitoring down` stops it and retains the volumes. [Deployment guide](infra/DEPLOYMENT.md)

</details>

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
| [Benchmarks](BENCHMARKS.md) | WikiQA ranking, transfer checks, retrieval and Apple GPU measurements |
| [Roadmap](ROADMAP.md) | Verified milestones and public launch dependencies |
