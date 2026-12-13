import os
from dataclasses import dataclass
from pathlib import Path

VT_ARC_BASE_URL = "https://llm-api.arc.vt.edu/api/v1"
VT_ARC_DEFAULT_MODEL = "gpt-oss-120b"


@dataclass(frozen=True)
class Config:
    data: Path
    auth_url: str
    publishable_key: str
    dsn: str
    source: str
    inference: str
    allow_paid: bool
    model_path: str
    origins: tuple[str, ...]
    branch_model: str = ""

    @classmethod
    def load(cls):
        cfg = cls(
            Path(os.getenv("BURROW_DATA", ".burrow/state")),
            os.getenv("SUPABASE_URL", "").rstrip("/"),
            os.getenv("SUPABASE_PUBLISHABLE_KEY", ""),
            os.getenv("DATABASE_URL", ""),
            os.getenv("BURROW_SOURCE", "wikipedia"),
            os.getenv("BURROW_INFERENCE", "extractive"),
            os.getenv("BURROW_ALLOW_PAID") == "1",
            os.getenv("BURROW_EMBEDDING_PATH", ""),
            tuple(
                os.getenv("BURROW_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",")
            ),
            os.getenv("BURROW_BRANCH_MODEL", ""),
        )
        if bool(cfg.auth_url) != bool(cfg.publishable_key) or bool(cfg.dsn) != bool(cfg.auth_url):
            raise RuntimeError("Configure Supabase URL, publishable key and database URL together")
        if cfg.source not in {"wikipedia", "exa"} or cfg.inference not in {
            "extractive",
            "vllm",
            "vt_arc",
            "openai",
        }:
            raise RuntimeError("Unknown research provider")
        if cfg.inference == "vt_arc" and not os.getenv("VT_ARC_API_KEY", "").strip():
            raise RuntimeError("Configure VT_ARC_API_KEY to use Virginia Tech ARC")
        if (cfg.source == "exa" or cfg.inference == "openai") and not cfg.allow_paid:
            raise RuntimeError("Commercial providers require BURROW_ALLOW_PAID=1")
        if cfg.allow_paid and not cfg.dsn:
            raise RuntimeError("Commercial mode requires authenticated PostgreSQL storage")
        if os.getenv("BURROW_PUBLIC") == "1" and not cfg.auth_url:
            raise RuntimeError("Public deployments require Supabase Auth")
        if cfg.branch_model and (
            not cfg.model_path or cfg.auth_url or cfg.allow_paid or cfg.inference != "extractive"
        ):
            raise RuntimeError("Branch experiments require local storage, MiniLM and excerpt mode")
        return cfg
