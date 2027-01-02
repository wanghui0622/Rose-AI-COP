from __future__ import annotations

import os
from pathlib import Path


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(_env("ROSE_DATA_DIR", default=str(ROOT_DIR / "data")))
DB_PATH = DATA_DIR / "rose_cop.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

HOST = _env("ROSE_HOST", default="0.0.0.0")
PORT = int(_env("ROSE_PORT", default="8080"))

LLM_API_KEY = _env("ROSE_LLM_API_KEY", "OPENAI_API_KEY")
LLM_BASE_URL = _env("ROSE_LLM_BASE_URL", "OPENAI_BASE_URL", default="https://api.openai.com/v1").rstrip("/")
LLM_MODEL = _env("ROSE_LLM_MODEL", "OPENAI_MODEL", default="gpt-4o-mini")
LLM_TIMEOUT_SECONDS = float(_env("ROSE_LLM_TIMEOUT_SECONDS", default="45"))

DEFAULT_SOLVE_TIME_LIMIT = float(_env("ROSE_SOLVE_TIME_LIMIT", default="10"))
SCHEDULER_POLL_SECONDS = float(_env("ROSE_SCHEDULER_POLL_SECONDS", default="0.25"))
WEBHOOK_TIMEOUT_SECONDS = float(_env("ROSE_WEBHOOK_TIMEOUT_SECONDS", default="3"))


def llm_enabled() -> bool:
    return bool(LLM_API_KEY)
