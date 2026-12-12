# Benchmarks

These measurements were collected on December 12, 2026 on an Apple M5 with 24 GB of unified memory. They answer two narrow questions. Can the ranker find a known source among eleven plausible passages? How quickly can one local model serve eight short, evidence-backed questions?

## Retrieval

The eight questions each have one labelled relevant passage in the Webb field guide. Recall@3 is the fraction that place that passage in the top three. Mean reciprocal rank (MRR) averages the reciprocal of its position.

| Ranker | Top-three hits | Recall@3 | MRR |
| --- | ---: | ---: | ---: |
| Lexical token overlap | 6/8 | 0.75 | 0.806 |
| MiniLM, 384 dimensions | 8/8 | 1.00 | 1.000 |

MiniLM retrieved the orbit-distance and sunshield-insulation passages that lexical ranking missed in its top three. This is an astronomy fixture with short documents and one label per question. More domains, ambiguous questions and irrelevant candidates are needed before drawing conclusions about live research. The raw rows include individual ranks and times, including cold model loading on the first MiniLM call. [Retrieval results](benchmarks/results/retrieval-m5.json) · [Workloads](benchmarks/workloads.json)

```sh
scripts/setup-embeddings.sh
PYTHONPATH=apps/api .venv/bin/python benchmarks/evaluate.py \
  --model-path .burrow/models/minilm --out .burrow/eval/retrieval.json
```

## Apple GPU inference

Both runs used `mlx-community/Qwen2.5-1.5B-Instruct-4bit` at revision `8b403126fc14f14cfc99bb4cfa72ecbc129ea677`, vLLM Metal 0.35.0, a 4,096-token context and four maximum simultaneous sequences. The client streamed completions at temperature zero with a 96-token output cap. Each request included one known passage and requested a short JSON answer. The same eight workloads ran at both concurrency levels on a warm server.

| Concurrent requests | Valid responses | Requests/s | Aggregate output tokens/s | Median time to first content | p95 request latency |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 8/8 | 1.30 | 38.78 | 104 ms | 1.007 s |
| 4 | 8/8 | 3.75 | 111.60 | 96 ms | 1.139 s |

Each run recorded 786 input tokens and 238 output tokens in total. Aggregate tokens/s divides total output tokens by wall-clock batch duration. Per-request timing starts after admission by the client semaphore. With eight observations, nearest-rank p95 is the slowest request. Prefix caching and sequential runs can affect this comparison. Each answer contained an accepted answer string and returned the supplied `S1` on both runs. A single offered source makes citation selection trivial. This check does not measure whether live graph relationships are supported by multiple retrieved passages. [Concurrency 1 data](benchmarks/results/metal-c1.json) · [Concurrency 4 data](benchmarks/results/metal-c4.json)

The measured server used its default KV cache allocation and reported 8.15 GiB available for that cache. Peak process memory and Apple GPU utilization were unmeasured. The development launcher now caps KV cache at 512 MiB. Record the cap when collecting a new result. The JSON stores per-request token counts, timings, responses and source URLs. Unknown cost fields are `null`.

To run another pair against the development server, start `scripts/serve-metal.sh`, warm it with a request, then run the following. Pick a new output name for each configuration.

```sh
BURROW_BENCH_NAME=metal-512m scripts/benchmark.sh \
  --model burrow-qwen --revision 8b403126fc14f14cfc99bb4cfa72ecbc129ea677 \
  --hardware 'Apple M5, 24 GB unified memory' \
  --configuration 'vLLM Metal 0.35.0, MLX 4-bit, 4096 context, 4 sequences, 512 MiB KV cache'
```

## VT ARC comparison

The runner accepts `--base https://llm-api.arc.vt.edu/api/v1 --model gpt-oss-120b`. Export the server-only `VT_ARC_API_KEY` into the benchmark process and supply the same workloads, concurrency, revision and configuration metadata used for other runs. Record the model ID and run date if ARC does not expose a weight revision. The 96-token cap can truncate reasoning-model answers. Report any failures and label any reruns that change this cap. No live ARC measurements have been collected.

## Next comparison

Run CUDA FP16 on an existing authorized NVIDIA host, then repeat with fixed prompts, cold and warm caches, repeated trials and longer contexts. Run the benchmark client on the GPU host to capture its local `nvidia-smi` samples. Capture vLLM cache occupancy alongside DCGM memory and utilization. An authorized hosted comparison can use the same runner with the provider's model identifier, explicit token prices, `--allow-paid` and `BURROW_ALLOW_PAID=1`. Hardware-hour estimates should include idle time separately. CUDA measurements, hosted results and a cross-provider cost comparison are pending.

For application quality, evaluate the entire search-to-graph path on held-out topics. Score whether each node answers the question, whether its explanation follows from the cited text, and whether each edge has evidence. An early live sample introduced an unsupported causal explanation. That observation prompted the model-selected source sentence contract for local inference and a requirement to manually assess edge wording before public launch.
