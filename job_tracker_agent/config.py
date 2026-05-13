from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    project_root: Path
    llm_provider: str
    llm_model: str
    llm_timeout_seconds: float
    ollama_base_url: str
    openai_api_key: str | None
    gmail_credentials_path: Path
    gmail_token_path: Path
    workbook_path: Path
    state_path: Path
    base_gmail_query: str
    default_days_back: int
    max_messages_per_day: int
    timezone_name: str
    skip_keyword_filter: bool


def load_settings(project_root: Path | None = None) -> Settings:
    root = (project_root or Path.cwd()).resolve()
    load_dotenv(root / ".env")

    return Settings(
        project_root=root,
        llm_provider=os.getenv("LLM_PROVIDER", "ollama").strip().lower(),
        llm_model=os.getenv("LLM_MODEL", "qwen3:8b").strip(),
        llm_timeout_seconds=_get_float_env("LLM_TIMEOUT_SECONDS", 60.0),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/"),
        openai_api_key=_get_optional_env("OPENAI_API_KEY"),
        gmail_credentials_path=_resolve_path(
            root,
            os.getenv("GMAIL_CREDENTIALS_PATH", "credentials/credentials.json"),
        ),
        gmail_token_path=_resolve_path(
            root,
            os.getenv("GMAIL_TOKEN_PATH", "credentials/token.json"),
        ),
        workbook_path=_resolve_path(
            root,
            os.getenv("JOB_TRACKER_WORKBOOK_PATH", "data/job_tracker.xlsx"),
        ),
        state_path=_resolve_path(
            root,
            os.getenv("JOB_TRACKER_STATE_PATH", "data/state.json"),
        ),
        base_gmail_query=os.getenv(
            "JOB_TRACKER_BASE_GMAIL_QUERY",
            "-label:spam -label:trash -in:chats",
        ).strip(),
        default_days_back=_get_int_env("JOB_TRACKER_DEFAULT_DAYS_BACK", 30),
        max_messages_per_day=_get_int_env("JOB_TRACKER_MAX_MESSAGES_PER_DAY", 200),
        timezone_name=os.getenv("JOB_TRACKER_TIMEZONE", "America/New_York").strip(),
        skip_keyword_filter=_get_bool_env("JOB_TRACKER_SKIP_KEYWORD_FILTER", False),
    )


def _resolve_path(root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    return (root / path).resolve()


def _get_optional_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    return int(raw.strip())


def _get_float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    return float(raw.strip())


def _get_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
