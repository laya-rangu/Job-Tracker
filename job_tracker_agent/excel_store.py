from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from job_tracker_agent.models import GmailMessage, JobEmailExtraction

APPLICATIONS_SHEET = "Applications"
EMAIL_LOG_SHEET = "Email Log"
RUN_HISTORY_SHEET = "Run History"

APPLICATION_HEADERS = [
    "application_key",
    "company_name",
    "role_title",
    "applied_date",
    "applied_date_source",
    "status",
    "status_details",
    "latest_email_date",
    "latest_email_subject",
    "latest_email_sender",
    "confidence",
    "notes",
    "needs_review",
    "thread_id",
    "message_id",
    "source_history_count",
    "created_at",
    "last_updated",
]

EMAIL_LOG_HEADERS = [
    "logged_at",
    "message_id",
    "thread_id",
    "gmail_rfc822_message_id",
    "email_date",
    "subject",
    "sender",
    "company_name",
    "role_title",
    "applied_date",
    "applied_date_source",
    "status",
    "status_details",
    "confidence",
    "needs_review",
    "notes",
]

RUN_HISTORY_HEADERS = [
    "run_started_at",
    "run_finished_at",
    "day_from",
    "day_to",
    "days_processed",
    "messages_scanned",
    "candidate_messages",
    "job_emails_logged",
    "applications_created",
    "applications_updated",
    "skipped_duplicates",
    "errors",
    "status",
]

STATUS_PRIORITY = {
    "unknown": 0,
    "applied": 1,
    "under_review": 2,
    "assessment": 3,
    "interview": 4,
    "offer": 5,
    "rejected": 5,
    "withdrawn": 5,
}


@dataclass
class RecordResult:
    created_application: bool = False
    updated_application: bool = False
    logged_email: bool = False
    skipped_duplicate: bool = False


class ExcelTrackerStore:
    def __init__(self, workbook_path: Path) -> None:
        self._path = workbook_path
        self._path.parent.mkdir(parents=True, exist_ok=True)

        if self._path.exists():
            self._workbook = load_workbook(self._path)
        else:
            self._workbook = Workbook()
            default_sheet = self._workbook.active
            self._workbook.remove(default_sheet)

        self._applications = self._ensure_sheet(APPLICATIONS_SHEET, APPLICATION_HEADERS)
        self._email_log = self._ensure_sheet(EMAIL_LOG_SHEET, EMAIL_LOG_HEADERS)
        self._run_history = self._ensure_sheet(RUN_HISTORY_SHEET, RUN_HISTORY_HEADERS)

        self._app_columns = self._header_map(self._applications)
        self._email_log_columns = self._header_map(self._email_log)
        self._run_history_columns = self._header_map(self._run_history)
        self._application_index = self._build_index(self._applications, "application_key")
        self._thread_index = self._build_index(self._applications, "thread_id")
        self._company_role_index = self._build_company_role_index()
        self._logged_message_ids = self._build_logged_message_ids()

    def save(self) -> None:
        self._workbook.save(self._path)

    def has_logged_message(self, message_id: str) -> bool:
        return message_id in self._logged_message_ids

    def record_email(
        self,
        message: GmailMessage,
        extraction: JobEmailExtraction,
    ) -> RecordResult:
        if self.has_logged_message(message.message_id):
            return RecordResult(skipped_duplicate=True)

        now = _utc_now_iso()
        application_key = build_application_key(message, extraction)
        result = RecordResult()

        row_index = self._find_application_row(message, extraction, application_key)
        if row_index is None:
            self._append_application_row(
                application_key=application_key,
                message=message,
                extraction=extraction,
                created_at=now,
            )
            result.created_application = True
        else:
            changed = self._update_application_row(
                row_index=row_index,
                message=message,
                extraction=extraction,
                last_updated=now,
            )
            result.updated_application = changed

        self._append_email_log_row(message, extraction, logged_at=now)
        self._logged_message_ids.add(message.message_id)
        result.logged_email = True
        return result

    def append_run_history(self, payload: dict[str, Any]) -> None:
        self._run_history.append(
            [payload.get(header) for header in RUN_HISTORY_HEADERS]
        )

    def _append_application_row(
        self,
        application_key: str,
        message: GmailMessage,
        extraction: JobEmailExtraction,
        created_at: str,
    ) -> None:
        row = {
            "application_key": application_key,
            "company_name": extraction.company_name,
            "role_title": extraction.role_title,
            "applied_date": extraction.applied_date,
            "applied_date_source": extraction.applied_date_source,
            "status": extraction.status,
            "status_details": extraction.status_details,
            "latest_email_date": message.received_at.isoformat(),
            "latest_email_subject": message.subject,
            "latest_email_sender": message.sender,
            "confidence": extraction.confidence,
            "notes": extraction.notes,
            "needs_review": extraction.needs_review,
            "thread_id": message.thread_id,
            "message_id": message.message_id,
            "source_history_count": 1,
            "created_at": created_at,
            "last_updated": created_at,
        }
        self._applications.append([row.get(header) for header in APPLICATION_HEADERS])
        self._index_row(self._applications.max_row)

    def _update_application_row(
        self,
        row_index: int,
        message: GmailMessage,
        extraction: JobEmailExtraction,
        last_updated: str,
    ) -> bool:
        changed = False

        changed |= self._set_if_better_text(
            self._applications,
            row_index,
            self._app_columns["company_name"],
            extraction.company_name,
        )
        changed |= self._set_if_better_text(
            self._applications,
            row_index,
            self._app_columns["role_title"],
            extraction.role_title,
        )
        changed |= self._set_applied_date(
            row_index=row_index,
            applied_date=extraction.applied_date,
            applied_date_source=extraction.applied_date_source,
        )
        changed |= self._set_status(
            row_index=row_index,
            new_status=extraction.status,
            new_details=extraction.status_details,
            new_email_date=message.received_at.isoformat(),
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["latest_email_date"],
            message.received_at.isoformat(),
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["latest_email_subject"],
            message.subject,
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["latest_email_sender"],
            message.sender,
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["message_id"],
            message.message_id,
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["thread_id"],
            message.thread_id,
        )
        changed |= self._set_confidence(row_index, extraction.confidence)
        changed |= self._set_review_flag(row_index, extraction.needs_review)
        changed |= self._set_if_better_text(
            self._applications,
            row_index,
            self._app_columns["notes"],
            extraction.notes,
        )

        history_count_col = self._app_columns["source_history_count"]
        current_count = self._applications.cell(row=row_index, column=history_count_col).value
        next_count = int(current_count or 0) + 1
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            history_count_col,
            next_count,
        )
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            self._app_columns["last_updated"],
            last_updated,
        )
        self._index_row(row_index)
        return changed

    def _append_email_log_row(
        self,
        message: GmailMessage,
        extraction: JobEmailExtraction,
        logged_at: str,
    ) -> None:
        row = {
            "logged_at": logged_at,
            "message_id": message.message_id,
            "thread_id": message.thread_id,
            "gmail_rfc822_message_id": message.gmail_rfc822_message_id,
            "email_date": message.received_at.isoformat(),
            "subject": message.subject,
            "sender": message.sender,
            "company_name": extraction.company_name,
            "role_title": extraction.role_title,
            "applied_date": extraction.applied_date,
            "applied_date_source": extraction.applied_date_source,
            "status": extraction.status,
            "status_details": extraction.status_details,
            "confidence": extraction.confidence,
            "needs_review": extraction.needs_review,
            "notes": extraction.notes,
        }
        self._email_log.append([row.get(header) for header in EMAIL_LOG_HEADERS])

    def _set_applied_date(
        self,
        row_index: int,
        applied_date: str | None,
        applied_date_source: str,
    ) -> bool:
        if not applied_date:
            return False

        date_col = self._app_columns["applied_date"]
        source_col = self._app_columns["applied_date_source"]
        existing_date = self._applications.cell(row=row_index, column=date_col).value
        existing_source = (
            self._applications.cell(row=row_index, column=source_col).value or "unknown"
        )

        should_replace = False
        if not existing_date:
            should_replace = True
        elif existing_source == "email_received_date" and applied_date_source == "explicit_in_email":
            should_replace = True

        changed = False
        if should_replace:
            changed |= self._set_if_changed(
                self._applications,
                row_index,
                date_col,
                applied_date,
            )
            changed |= self._set_if_changed(
                self._applications,
                row_index,
                source_col,
                applied_date_source,
            )
        return changed

    def _set_status(
        self,
        row_index: int,
        new_status: str,
        new_details: str | None,
        new_email_date: str,
    ) -> bool:
        status_col = self._app_columns["status"]
        details_col = self._app_columns["status_details"]
        email_date_col = self._app_columns["latest_email_date"]

        current_status = self._applications.cell(row=row_index, column=status_col).value or "unknown"
        current_email_date = self._applications.cell(row=row_index, column=email_date_col).value or ""

        if not should_replace_status(current_status, new_status, current_email_date, new_email_date):
            return False

        changed = False
        changed |= self._set_if_changed(self._applications, row_index, status_col, new_status)
        changed |= self._set_if_changed(
            self._applications,
            row_index,
            details_col,
            new_details,
        )
        return changed

    def _set_confidence(self, row_index: int, confidence: float) -> bool:
        confidence_col = self._app_columns["confidence"]
        current = self._applications.cell(row=row_index, column=confidence_col).value
        if current is None or float(confidence) >= float(current):
            return self._set_if_changed(
                self._applications,
                row_index,
                confidence_col,
                confidence,
            )
        return False

    def _set_review_flag(self, row_index: int, needs_review: bool) -> bool:
        review_col = self._app_columns["needs_review"]
        current = bool(self._applications.cell(row=row_index, column=review_col).value)
        return self._set_if_changed(
            self._applications,
            row_index,
            review_col,
            current or needs_review,
        )

    def _ensure_sheet(self, name: str, headers: list[str]) -> Worksheet:
        if name not in self._workbook.sheetnames:
            worksheet = self._workbook.create_sheet(title=name)
            worksheet.append(headers)
            return worksheet

        worksheet = self._workbook[name]
        if worksheet.max_row == 1 and worksheet.max_column == 1 and worksheet["A1"].value is None:
            worksheet.delete_rows(1, 1)

        existing_headers = [cell.value for cell in worksheet[1]] if worksheet.max_row >= 1 else []
        if not existing_headers:
            worksheet.append(headers)
            return worksheet

        for index, header in enumerate(headers, start=1):
            current = worksheet.cell(row=1, column=index).value
            if current != header:
                worksheet.cell(row=1, column=index, value=header)

        return worksheet

    def _header_map(self, worksheet: Worksheet) -> dict[str, int]:
        return {
            str(worksheet.cell(row=1, column=column).value): column
            for column in range(1, worksheet.max_column + 1)
        }

    def _build_index(self, worksheet: Worksheet, key_header: str) -> dict[str, int]:
        key_column = self._header_map(worksheet)[key_header]
        index: dict[str, int] = {}
        for row in range(2, worksheet.max_row + 1):
            key = worksheet.cell(row=row, column=key_column).value
            if key:
                index[str(key)] = row
        return index

    def _build_logged_message_ids(self) -> set[str]:
        message_col = self._email_log_columns["message_id"]
        message_ids: set[str] = set()
        for row in range(2, self._email_log.max_row + 1):
            value = self._email_log.cell(row=row, column=message_col).value
            if value:
                message_ids.add(str(value))
        return message_ids

    def _build_company_role_index(self) -> dict[str, int]:
        index: dict[str, int] = {}
        company_col = self._app_columns["company_name"]
        role_col = self._app_columns["role_title"]

        for row in range(2, self._applications.max_row + 1):
            company = self._applications.cell(row=row, column=company_col).value
            role = self._applications.cell(row=row, column=role_col).value
            key = build_company_role_key(company, role)
            if key:
                index[key] = row
        return index

    @staticmethod
    def _set_if_changed(
        worksheet: Worksheet,
        row_index: int,
        column_index: int,
        new_value: Any,
    ) -> bool:
        cell = worksheet.cell(row=row_index, column=column_index)
        if cell.value == new_value:
            return False
        cell.value = new_value
        return True

    @staticmethod
    def _set_if_better_text(
        worksheet: Worksheet,
        row_index: int,
        column_index: int,
        new_value: str | None,
    ) -> bool:
        if not new_value:
            return False
        current_value = worksheet.cell(row=row_index, column=column_index).value
        if not current_value or len(str(new_value)) > len(str(current_value)):
            return ExcelTrackerStore._set_if_changed(
                worksheet,
                row_index,
                column_index,
                new_value,
            )
        return False

    def _find_application_row(
        self,
        message: GmailMessage,
        extraction: JobEmailExtraction,
        application_key: str,
    ) -> int | None:
        if application_key in self._application_index:
            return self._application_index[application_key]

        if message.thread_id and message.thread_id in self._thread_index:
            return self._thread_index[message.thread_id]

        company_role_key = build_company_role_key(
            extraction.company_name,
            extraction.role_title,
        )
        if company_role_key and company_role_key in self._company_role_index:
            return self._company_role_index[company_role_key]

        if company_role_key:
            prefix = f"{company_role_key}|"
            for key, row_index in self._application_index.items():
                if key == company_role_key or key.startswith(prefix):
                    return row_index

        return None

    def _index_row(self, row_index: int) -> None:
        application_key = self._applications.cell(
            row=row_index,
            column=self._app_columns["application_key"],
        ).value
        thread_id = self._applications.cell(
            row=row_index,
            column=self._app_columns["thread_id"],
        ).value
        company = self._applications.cell(
            row=row_index,
            column=self._app_columns["company_name"],
        ).value
        role = self._applications.cell(
            row=row_index,
            column=self._app_columns["role_title"],
        ).value

        if application_key:
            self._application_index[str(application_key)] = row_index
        if thread_id:
            self._thread_index[str(thread_id)] = row_index

        company_role_key = build_company_role_key(company, role)
        if company_role_key:
            self._company_role_index[company_role_key] = row_index


def build_application_key(message: GmailMessage, extraction: JobEmailExtraction) -> str:
    company = _normalize_key_part(extraction.company_name)
    role = _normalize_key_part(extraction.role_title)
    applied_date = extraction.applied_date or ""

    if company and role and applied_date:
        return f"{company}|{role}|{applied_date}"
    if company and role:
        return f"{company}|{role}"
    if company and applied_date:
        return f"{company}|{applied_date}"
    if message.thread_id:
        return f"thread|{message.thread_id}"
    return f"message|{message.message_id}"


def build_company_role_key(company_name: str | None, role_title: str | None) -> str:
    company = _normalize_key_part(company_name)
    role = _normalize_key_part(role_title)
    if company and role:
        return f"{company}|{role}"
    return ""


def should_replace_status(
    current_status: str,
    new_status: str,
    current_email_date: str,
    new_email_date: str,
) -> bool:
    if not new_status or new_status == "unknown":
        return current_status in {"", "unknown", None}

    current_priority = STATUS_PRIORITY.get(current_status or "unknown", 0)
    new_priority = STATUS_PRIORITY.get(new_status, 0)

    if new_priority > current_priority:
        return True
    if new_priority < current_priority:
        return False
    return new_email_date >= current_email_date


def _normalize_key_part(value: str | None) -> str:
    if not value:
        return ""
    return "_".join(value.strip().lower().split())


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
