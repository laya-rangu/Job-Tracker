from __future__ import annotations

import argparse
import json
import logging
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from job_tracker_agent.config import load_settings
from job_tracker_agent.excel_store import ExcelTrackerStore
from job_tracker_agent.gmail_auth import build_gmail_service
from job_tracker_agent.gmail_client import GmailClient
from job_tracker_agent.pipeline import JobTrackerPipeline


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args()
    settings = load_settings(Path.cwd())

    if args.command == "doctor":
        return run_doctor(settings)
    if args.command == "init-workbook":
        return run_init_workbook(settings)
    if args.command == "test-gmail":
        return run_test_gmail(settings, args.day, args.max_messages)
    if args.command == "run":
        return run_pipeline(settings, args)

    parser.print_help()
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job_tracker_agent",
        description="Track job application emails from Gmail into Excel.",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("doctor", help="Check local configuration and required files.")
    subparsers.add_parser("init-workbook", help="Create the Excel workbook and required sheets.")

    gmail_parser = subparsers.add_parser("test-gmail", help="Authenticate Gmail and preview one day.")
    gmail_parser.add_argument(
        "--day",
        type=parse_date,
        required=True,
        help="Day to inspect in YYYY-MM-DD format.",
    )
    gmail_parser.add_argument(
        "--max-messages",
        type=int,
        default=5,
        help="Maximum messages to preview for that day.",
    )

    run_parser = subparsers.add_parser("run", help="Process Gmail and update the workbook.")
    run_parser.add_argument("--since", type=parse_date, help="Start date in YYYY-MM-DD format.")
    run_parser.add_argument("--until", type=parse_date, help="End date in YYYY-MM-DD format.")
    run_parser.add_argument(
        "--days-back",
        type=int,
        help="When no state exists, backfill this many days.",
    )
    run_parser.add_argument(
        "--max-messages-per-day",
        type=int,
        help="Override the per-day Gmail scan cap.",
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run extraction without writing to Excel or state.",
    )

    return parser


def run_doctor(settings) -> int:
    print(f"Project root: {settings.project_root}")
    print(f"LLM provider: {settings.llm_provider}")
    print(f"LLM model: {settings.llm_model}")
    print(f"LLM timeout seconds: {settings.llm_timeout_seconds}")
    if settings.llm_provider == "ollama":
        print(f"Ollama base URL: {settings.ollama_base_url}")
        try:
            with urlopen(f"{settings.ollama_base_url}/api/tags", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            models = payload.get("models", [])
            configured_model_available = any(
                (model.get("model") == settings.llm_model)
                or (model.get("name") == settings.llm_model)
                for model in models
            )
            print(f"Ollama reachable: yes ({len(models)} local models found)")
            print(
                "Configured Ollama model present: "
                f"{'yes' if configured_model_available else 'no'}"
            )
        except URLError:
            print("Ollama reachable: no")
            print("Configured Ollama model present: no")
    else:
        print(f"OpenAI key present: {'yes' if settings.openai_api_key else 'no'}")
    print(
        f"Gmail credentials file: {settings.gmail_credentials_path} "
        f"({'found' if settings.gmail_credentials_path.exists() else 'missing'})"
    )
    print(
        f"Gmail token file: {settings.gmail_token_path} "
        f"({'found' if settings.gmail_token_path.exists() else 'missing'})"
    )
    print(f"Workbook path: {settings.workbook_path}")
    print(f"State path: {settings.state_path}")
    print(f"Base Gmail query: {settings.base_gmail_query}")
    return 0


def run_init_workbook(settings) -> int:
    store = ExcelTrackerStore(settings.workbook_path)
    store.save()
    print(f"Initialized workbook at {settings.workbook_path}")
    return 0


def run_test_gmail(settings, target_day: date, max_messages: int) -> int:
    service = build_gmail_service(settings.gmail_credentials_path, settings.gmail_token_path)
    client = GmailClient(service, base_query=settings.base_gmail_query)
    messages = client.list_messages_for_day(target_day, max_results=max_messages)

    print(f"Found {len(messages)} Gmail messages on {target_day.isoformat()}")
    for item in messages[:max_messages]:
        email = client.get_message(item["id"])
        print(
            f"- {email.received_at.isoformat()} | {email.sender} | {email.subject}"
        )
    return 0


def run_pipeline(settings, args) -> int:
    if settings.llm_provider == "openai" and not settings.openai_api_key:
        raise SystemExit("OPENAI_API_KEY is missing. Add it to your .env file first.")

    pipeline = JobTrackerPipeline(settings)
    stats = pipeline.run(
        since=args.since,
        until=args.until,
        days_back=args.days_back,
        max_messages_per_day=args.max_messages_per_day,
        dry_run=args.dry_run,
    )
    print(
        "Run complete | "
        f"days={stats.days_processed} "
        f"scanned={stats.messages_scanned} "
        f"candidates={stats.candidate_messages} "
        f"logged={stats.job_emails_logged} "
        f"created={stats.applications_created} "
        f"updated={stats.applications_updated} "
        f"errors={stats.errors}"
    )
    return 0


def parse_date(value: str) -> date:
    return date.fromisoformat(value)
