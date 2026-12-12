"""Prepare loopback-only monitoring secrets without printing credentials."""

import os
import secrets
from pathlib import Path

root = Path(".burrow/monitoring")
root.mkdir(parents=True, exist_ok=True, mode=0o700)
for name in ("metrics-token", "grafana-password", "vllm-targets.json", "gpu-targets.json"):
    path = root / name
    try:
        with path.open("x") as f:
            f.write(("[]" if name.endswith("json") else secrets.token_urlsafe(32)) + "\n")
    except FileExistsError:
        continue
    # Directory access is restricted on the host. Container UIDs need read access to mounted files.
    path.chmod(0o644)
env = Path(".env")
current = env.read_text() if env.exists() else ""
if not any(
    l.startswith("BURROW_METRICS_TOKEN=") and l.split("=", 1)[1].strip() for l in current.splitlines()
):
    lines = [l for l in current.splitlines() if not l.startswith("BURROW_METRICS_TOKEN=")]
    lines.append("BURROW_METRICS_TOKEN=" + (root / "metrics-token").read_text().strip())
    with os.fdopen(os.open(env, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write("\n".join(lines) + "\n")
