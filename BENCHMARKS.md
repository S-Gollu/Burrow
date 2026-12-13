# Benchmarks

These measurements were collected on December 12, 2026 on an Apple M5 with 24 GB of unified memory. They cover branch ranking, source retrieval and local inference.

## Branch ranking

The task is to pick useful next concepts given an original question and a selected concept. The [synthetic dataset](benchmarks/branches.json) has 40 topics. Each pairs two distinct questions with a shared context and six candidates. Each question labels two branches useful. The 480 binary judgments were authored together with the examples by an AI assistant. No private maps or user feedback were used.

The fixed topic split puts 24 topics (48 questions) in training, 6 (12) in validation and 10 (20) in testing. Each training question yields eight comparisons, one for each useful branch paired with each distractor. The [training script](benchmarks/train_branches.py) checks for repeated questions, duplicate concepts and candidate passages shared across splits.

| Evaluation | Ranker | Useful first | Recall@3 | nDCG@3 |
| --- | --- | ---: | ---: | ---: |
| Held-out topics | Burrow | 17/20 | 95% | 0.899 |
| Held-out topics | MiniLM | 12/20 | 82.5% | 0.738 |
| Held-out topics | Keyword | 8/20 | 57.5% | 0.507 |
| Webb passages | Burrow | 7/8 | 100% | 0.938 |
| Webb passages | MiniLM | 8/8 | 100% | 1.000 |
| Webb passages | Keyword | 6/8 | 75% | 0.750 |

Useful first counts questions with a useful top result. Recall@3 averages the fraction of labeled branches captured in the first three. nDCG@3 discounts lower positions by the base-2 logarithm of rank plus one and divides by the best possible score for that question. Scores use the same candidates in the same starting order for each method. Ties preserve that order.

Keyword uses Jaccard similarity of normalized word sets. MiniLM uses cosine similarity of frozen embeddings. Both compare the question with the candidate title and passage. [Burrow](apps/api/burrow/branches.py) uses five cosine similarities and three token overlaps, including signals from the selected concept and source passage. This comparison measures the combined effect of training and additional inputs. It cannot isolate the effect of learning alone.

On the sideways plate motion question, Burrow put strike-slip faults and elastic rebound first and second. MiniLM ranked plate tectonics first. On the separate [Webb questions](benchmarks/workloads.json), each with one reference among eleven NASA passages, MiniLM led. Burrow placed beryllium above the gold coating for a question about reflection. These small tests measure ordering within fixed lists. The shared synthetic writing style and labels limit conclusions about real searches. A stronger follow-up would ask independent readers to judge anonymized live candidates before seeing rankings.

### Reproduction

Use the [local setup](README.md#compare-branch-rankers), then run from the repository root with cached MiniLM weights.

```sh
HF_HUB_OFFLINE=1 PYTHONPATH=apps/api .venv/bin/python benchmarks/train_branches.py
```

PyTorch 2.8.0 on CPU used seed 31415, training-only feature normalization and a 160-parameter network with eight inputs, 16 tanh units and one scalar output. Full-batch AdamW (learning rate 0.01, weight decay 0.01) minimized the mean softplus of the distractor score minus the useful branch score across 384 pairs. Validation loss selected epoch 22. Training stopped at epoch 42 after 20 epochs without improvement. MiniLM weights stayed fixed.

The trainer reloads the selected weights before scoring both evaluation sets. It saves the checkpoint in `.burrow/models/branch-ranker.pt` locally and writes [the browser report](apps/web/src/branch-results.json) with dataset checksum, encoder revision, training and validation loss by epoch, labels and all rankings. A repeat run produced a byte-identical report. Use `--checkpoint` and `--report` with separate paths to preserve an existing run. Restart the local API to use new weights.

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
