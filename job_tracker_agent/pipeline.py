from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from job_tracker_agent.config import Settings
from job_tracker_agent.excel_store import ExcelTrackerStore
from job_tracker_agent.gmail_auth import build_gmail_service
from job_tracker_agent.gmail_client import GmailClient, likely_job_email
from job_tracker_agent.llm_extractor import LLMExtractor
from job_tracker_agent.models import RunStats
from job_tracker_agent.state_store import StateStore, TrackerState

LOGGER = logging.getLogger(__name__)


class JobTrackerPipeline:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._state_store = StateStore(settings.state_path)
        self._excel_store = ExcelTrackerStore(settings.workbook_path)
        self._gmail_client = GmailClient(
            build_gmail_service(settings.gmail_credentials_path, settings.gmail_token_path),
            base_query=settings.base_gmail_query,
        )
        self._extractor = LLMExtractor(settings)

    def run(
        self,
        since: date | None = None,
        until: date | None = None,
        days_back: int | None = None,
        max_messages_per_day: int | None = None,
        dry_run: bool = False,
    ) -> RunStats:
        tz = _load_timezone(self._settings.timezone_name)
        today = datetime.now(tz).date()
        state = self._state_store.load()

        start_day, end_day = resolve_date_window(
            today=today,
            state=state,
            explicit_since=since,
            explicit_until=until,
            default_days_back=days_back or self._settings.default_days_back,
        )

        stats = RunStats()
        run_started_at = _now_utc_iso()
        effective_max = max_messages_per_day or self._settings.max_messages_per_day
        current_state = state

        for target_day in iter_days(start_day, end_day):
            LOGGER.info("Scanning Gmail for %s", target_day.isoformat())
            message_refs = self._gmail_client.list_messages_for_day(
                target_day,
                max_results=effective_max,
            )
            stats.days_processed += 1

            for message_ref in message_refs:
                message_id = message_ref["id"]

                if self._excel_store.has_logged_message(message_id):
                    stats.skipped_duplicates += 1
                    continue

                try:
                    email = self._gmail_client.get_message(message_id)
                    stats.messages_scanned += 1

                    if not self._settings.skip_keyword_filter and not likely_job_email(email):
                        continue

                    stats.candidate_messages += 1
                    extraction = self._extractor.extract(email)
                    if not extraction.is_job_related:
                        continue

                    stats.job_emails_logged += 1
                    if dry_run:
                        LOGGER.info(
                            "Dry run: %s | %s | %s",
                            extraction.company_name,
                            extraction.applied_date,
                            extraction.status,
                        )
                        continue

                    result = self._excel_store.record_email(email, extraction)
                    if result.created_application:
                        stats.applications_created += 1
                    if result.updated_application:
                        stats.applications_updated += 1
                    if result.skipped_duplicate:
                        stats.skipped_duplicates += 1
                except Exception as exc:
                    stats.errors += 1
                    LOGGER.exception("Failed to process Gmail message %s: %s", message_id, exc)

            current_state = TrackerState(
                last_completed_day=target_day.isoformat(),
                last_run_finished_at=_now_utc_iso(),
            )
            if not dry_run:
                self._excel_store.save()
                self._state_store.save(current_state)

        run_finished_at = _now_utc_iso()
        if not dry_run:
            self._excel_store.append_run_history(
                {
                    "run_started_at": run_started_at,
                    "run_finished_at": run_finished_at,
                    "day_from": start_day.isoformat(),
                    "day_to": end_day.isoformat(),
                    "days_processed": stats.days_processed,
                    "messages_scanned": stats.messages_scanned,
                    "candidate_messages": stats.candidate_messages,
                    "job_emails_logged": stats.job_emails_logged,
                    "applications_created": stats.applications_created,
                    "applications_updated": stats.applications_updated,
                    "skipped_duplicates": stats.skipped_duplicates,
                    "errors": stats.errors,
                    "status": "ok" if stats.errors == 0 else "completed_with_errors",
                }
            )
            self._excel_store.save()
            self._state_store.save(
                TrackerState(
                    last_completed_day=current_state.last_completed_day,
                    last_run_finished_at=run_finished_at,
                )
            )

        LOGGER.info("Run finished: %s", asdict(stats))
        return stats


def resolve_date_window(
    today: date,
    state: TrackerState,
    explicit_since: date | None,
    explicit_until: date | None,
    default_days_back: int,
) -> tuple[date, date]:
    end_day = explicit_until or today

    if explicit_since:
        start_day = explicit_since
    elif state.last_completed_day:
        last_completed = date.fromisoformat(state.last_completed_day)
        start_day = today if last_completed >= today else last_completed + timedelta(days=1)
    else:
        start_day = today - timedelta(days=max(default_days_back - 1, 0))

    if start_day > end_day:
        start_day = end_day

    return start_day, end_day


def iter_days(start_day: date, end_day: date):
    current = start_day
    while current <= end_day:
        yield current
        current += timedelta(days=1)


def _now_utc_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _load_timezone(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(
            "Timezone data is missing for "
            f"{timezone_name}. Install the 'tzdata' package in your virtual environment "
            "or choose a different JOB_TRACKER_TIMEZONE in .env."
        ) from exc
