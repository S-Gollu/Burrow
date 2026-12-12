"""Run identical, evidence-backed QA prompts against OpenAI-compatible model servers."""

import argparse
import asyncio
import json
import math
import os
import platform
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from burrow.catalog import field_graph
from burrow.config import VT_ARC_BASE_URL


async def sample_gpu(samples, done):
    if not shutil.which("nvidia-smi"):
        return
    while not done.is_set():
        proc = await asyncio.create_subprocess_exec(
            "nvidia-smi",
            "--query-gpu=name,memory.used,utilization.gpu",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        data, _ = await proc.communicate()
        if proc.returncode:
            return
        samples.append({"time": time.time(), "gpus": data.decode().strip().splitlines()})
        try:
            await asyncio.wait_for(done.wait(), 1)
        except TimeoutError:
            pass


async def run(args):
    base = args.base.rstrip("/")
    if base == VT_ARC_BASE_URL:
        token = os.getenv("VT_ARC_API_KEY")
        if not token:
            raise SystemExit("Set VT_ARC_API_KEY for Virginia Tech ARC benchmarks.")
    elif base == "https://api.openai.com/v1":
        if os.getenv("BURROW_ALLOW_PAID") != "1" or not args.allow_paid:
            raise SystemExit("OpenAI benchmarks require explicit cost authorization and both opt-ins.")
        token = os.getenv("OPENAI_API_KEY")
    elif urlparse(base).hostname in {"localhost", "127.0.0.1", "::1"}:
        token = os.getenv("VLLM_API_KEY")
    else:
        raise SystemExit("Use the documented hosted endpoint or tunnel the private server to loopback.")
    headers = {"Authorization": "Bearer " + token} if token else {}
    graph = field_graph()
    cases = json.loads(Path("benchmarks/workloads.json").read_text())[: args.limit]
    gate = asyncio.Semaphore(args.concurrency)
    async with httpx.AsyncClient(headers=headers, timeout=120) as client:

        async def request(case):
            async with gate:
                n = next(n for n in graph.nodes if n.id == case["concept"])
                passage = graph.sources[n.citations[0]]
                messages = [
                    {
                        "role": "system",
                        "content": "Answer only from the supplied source. Return JSON with answer and source_id. Use a short answer.",
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "question": case["question"],
                                "source_id": "S1",
                                "source_title": passage.title,
                                "passage": passage.quote,
                            }
                        ),
                    },
                ]
                start = time.perf_counter()
                first = None
                fragments = []
                usage = {}
                row = {"question": case["question"], "source": passage.url}
                try:
                    async with client.stream(
                        "POST",
                        base + "/chat/completions",
                        json={
                            "model": args.model,
                            "messages": messages,
                            "temperature": 0,
                            "max_tokens": 96,
                            "stream": True,
                            "stream_options": {"include_usage": True},
                            "response_format": {"type": "json_object"},
                        },
                    ) as response:
                        response.raise_for_status()
                        async for line in response.aiter_lines():
                            if not line.startswith("data: "):
                                continue
                            payload = line[6:]
                            if payload == "[DONE]":
                                break
                            event = json.loads(payload)
                            usage = event.get("usage") or usage
                            for choice in event.get("choices", []):
                                text = choice.get("delta", {}).get("content")
                                if text:
                                    if first is None:
                                        first = time.perf_counter()
                                    fragments.append(text)
                    elapsed = time.perf_counter() - start
                    answer = json.loads("".join(fragments))
                    output = usage.get("completion_tokens")
                    row.update(
                        answer=answer,
                        correct=any(
                            v in str(answer.get("answer", "")).casefold() for v in case["answers"]
                        ),
                        citation_valid=answer.get("source_id") == "S1",
                        latency_s=elapsed,
                        ttft_s=first - start if first else None,
                        input_tokens=usage.get("prompt_tokens"),
                        output_tokens=output,
                        decode_tokens_per_s=(output - 1) / (elapsed - (first - start))
                        if output and output > 1 and first and elapsed > first - start
                        else None,
                    )
                except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    row.update(
                        error=type(exc).__name__,
                        latency_s=time.perf_counter() - start,
                        correct=False,
                        citation_valid=False,
                    )
                return row

        done = asyncio.Event()
        samples = []
        monitor = asyncio.create_task(sample_gpu(samples, done))
        start = time.perf_counter()
        try:
            rows = await asyncio.gather(*(request(c) for c in cases))
        finally:
            done.set()
            await monitor
        duration = time.perf_counter() - start
    good = [r for r in rows if "error" not in r]
    p95 = sorted(r["latency_s"] for r in rows)[math.ceil(0.95 * len(rows)) - 1]
    token_cost = None
    if (
        args.input_rate is not None
        and args.output_rate is not None
        and all(r.get("input_tokens") is not None and r.get("output_tokens") is not None for r in rows)
    ):
        token_cost = (
            sum(
                r["input_tokens"] * args.input_rate + r["output_tokens"] * args.output_rate
                for r in rows
            )
            / 1e6
        )
    return {
        "date": datetime.now(UTC).isoformat(),
        "host": platform.platform(),
        "hardware": args.hardware,
        "model": args.model,
        "revision": args.revision,
        "configuration": args.configuration,
        "concurrency": args.concurrency,
        "attempts": len(rows),
        "successful": len(good),
        "elapsed_s": duration,
        "requests_per_s": len(good) / duration,
        "p95_latency_s": p95,
        "answer_accuracy": sum(r["correct"] for r in rows) / len(rows),
        "citation_accuracy": sum(r["citation_valid"] for r in rows) / len(rows),
        "token_cost_usd": token_cost,
        "compute_window_usd": duration * args.hourly_rate / 3600
        if args.hourly_rate is not None
        else None,
        "gpu_samples": samples,
        "rows": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8001/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--hardware", required=True)
    p.add_argument("--configuration", required=True)
    p.add_argument("--limit", type=int, choices=range(1, 9), default=8)
    p.add_argument("--concurrency", type=int, choices=range(1, 9), default=1)
    p.add_argument("--allow-paid", action="store_true")
    for key in ("input-rate", "output-rate", "hourly-rate"):
        p.add_argument("--" + key, type=float)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = asyncio.run(run(args))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['successful']}/{report['attempts']} valid responses. Results saved to {args.out}")
    raise SystemExit(0 if report["successful"] == report["attempts"] else 1)
