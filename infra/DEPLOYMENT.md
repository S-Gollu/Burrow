# Deployment guide

The checked-in configuration supports independent web, API and inference deployments. The local application and monitoring images have run successfully. The following cloud topology is a deployment plan and requires verification on its destination.

## CPU API and database

1. Prepare a Supabase project with Auth, PostgreSQL and pgvector. Apply the files in `supabase/migrations` in timestamp order using the schema administrator. Keep the `burrow` schema private. Create a dedicated server login that may assume `burrow_api`, with no superuser or bypass-RLS privilege. Store its TLS database connection URL server-side. Local Supabase development uses the local CLI database login and restricts each application transaction to `burrow_api`.
2. On an authorized Linux CPU host, install Docker with Compose, check out the same revision and configure a private `.env`. Set `BURROW_PUBLIC=1`, `BURROW_ALLOW_PAID=0`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL`, and `BURROW_ORIGINS` to the exact HTTPS frontend origin. Add the frontend origin to the Supabase Auth redirect allowlist. Use `BURROW_SOURCE=wikipedia` and `BURROW_INFERENCE=extractive` for a working launch without token charges.
3. Run `docker compose up -d --build api`. Keep one API worker and expose only the HTTPS entry point. Forward `/api/` to the loopback port, disable proxy buffering for event streams and set proxy read timeouts above the 100-second research deadline. Keep private ports and `/metrics` off the public ingress. Trust forwarded client addresses only from the actual reverse proxy. Verify the observed rate-limit addresses after configuring the proxy.
4. For semantic retrieval in the API image, download the pinned MiniLM files with `scripts/setup-embeddings.sh`, build with `WITH_EMBEDDINGS=1`, and add a Compose override mounting `./.burrow/models/minilm:/models/minilm:ro` on `api`. Set `BURROW_EMBEDDING_PATH=/models/minilm` in the API environment. Use persistent storage and enable database backups before accepting user data.

### Hosted Burrow database

The hosted project’s Auth site URL is `http://127.0.0.1:5173` for the private workspace. Open email links on the same computer and in the same browser profile that created the guest map. The Vercel portfolio does not accept authentication callbacks.

The hosted Burrow project already has the research workspace and concept provenance migrations. Supabase assigned hosted migration versions `20261213013231` and `20261213013241` when it applied the checked-in SQL through its management connector. Match by migration name when inspecting this project's history. Align the recorded versions before using a CLI push against this project so the initial statements are not replayed.

## Vercel frontend

The portfolio project builds `apps/web` from GitHub on Node.js 24 with the Vite preset and `dist` as output. Enable access to files outside the project root. Set the install command to `cd ../.. && npm ci --include=dev --workspaces --include-workspace-root` so TypeScript and the root workspace tools are installed. The build command is `npm run build`. The public demo sets only `VITE_PUBLIC_DEMO=1` and needs no keys.

For a separate full workspace, omit `VITE_PUBLIC_DEMO`. At build time set `VITE_API_URL` to the HTTPS API origin without `/api`, plus `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. Every `VITE_` value is public. Deploy the same commit as the API. Verify sign-in, a new non-Webb map, an expansion, reload, a shared link in a separate browser and revocation. For a frontend-only demonstration, set `VITE_PUBLIC_DEMO=1` and omit the API and Auth settings.

## Optional NVIDIA inference host

Use an authorized NVIDIA Linux host with a compatible driver, Docker and NVIDIA Container Toolkit. Confirm `nvidia-smi` sees the GPU. `infra/gpu/compose.yaml` pins the model revision, vLLM image and exporter. Supply a private `VLLM_API_KEY` in the host environment, then run `docker compose -f infra/gpu/compose.yaml --profile monitoring up -d`. The model and exporter bind only to loopback. Provide a private authenticated path or SSH tunnel reachable from the application container. `127.0.0.1` inside the API container refers to the API container itself.

Set `BURROW_INFERENCE=vllm`, `VLLM_MODEL=burrow-qwen`, `VLLM_BASE_URL` to the private `/v1` endpoint and `VLLM_API_KEY` in the API environment. Validate a real graph and its evidence, run the benchmark on the GPU host, then stop the GPU when finished. An authorized hosted fallback additionally requires `BURROW_ALLOW_PAID=1`, valid authenticated storage and `OPENAI_API_KEY`. Commercial search separately requires `BURROW_SOURCE=exa` and `EXA_API_KEY`. Provider-side spend controls are necessary for an actual monetary ceiling. The application's daily reservations count operations.

## Monitoring and recovery

Initialize monitoring secrets with `python3 scripts/init-monitoring.py`. Start the `monitoring` Compose profile. Grafana uses the provisioned dashboard, and Prometheus scrapes the container API with a bearer token. For private GPU metrics, populate the ignored `vllm-targets.json` and `gpu-targets.json` with Prometheus file-discovery entries such as `[{"targets":["private-host:9400"]}]`, using addresses reachable from Prometheus. Verify targets are up and protect traffic between machines. Use an SSH tunnel to access the loopback dashboards.

Use UTC timestamps, compare API and research durations, and check cache, failure and token counters before changing the model or concurrency. A restart retains completed graphs in the configured store. Restore the previous application image for a code rollback and rehearse database restoration separately before any destructive migration. Stop or release all approved chargeable infrastructure according to its budget and retention plan.
