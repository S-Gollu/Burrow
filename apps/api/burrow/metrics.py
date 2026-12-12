from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("burrow_http_requests", "HTTP responses", ["route", "status"])
LATENCY = Histogram("burrow_http_seconds", "Time to response headers", ["route"])
WORK = Histogram(
    "burrow_research_seconds",
    "Research execution time",
    buckets=(0.1, 0.5, 1, 2, 5, 10, 20, 40, 80, 120),
)
ACTIVE = Gauge("burrow_active_runs", "Research tasks currently executing")
CACHE = Counter("burrow_cache", "Passage cache lookups", ["result"])
CALLS = Counter("burrow_inference", "Provider attempts", ["provider", "outcome"])
TOKENS = Counter("burrow_tokens", "Inference token usage", ["provider", "direction"])
COST = Counter(
    "burrow_estimated_usd", "Estimated inference cost from operator-supplied rates", ["provider"]
)
