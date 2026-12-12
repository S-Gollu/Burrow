"""Start the authenticated app with settings obtained only from the local Supabase CLI."""

import json
import os
import subprocess
from urllib.parse import urlsplit

settings = json.loads(
    subprocess.check_output(
        ["node_modules/.bin/supabase", "status", "-o", "json"], stderr=subprocess.DEVNULL
    )
)
if any(urlsplit(settings[k]).hostname not in {"127.0.0.1", "localhost"} for k in ("API_URL", "DB_URL")):
    raise SystemExit("Expected a local Supabase stack")
os.environ.update(
    SUPABASE_URL=settings["API_URL"],
    SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"],
    DATABASE_URL=settings["DB_URL"],
    VITE_SUPABASE_URL=settings["API_URL"],
    VITE_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"],
)
os.execv("scripts/dev.sh", ["scripts/dev.sh"])
