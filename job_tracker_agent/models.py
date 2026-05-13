from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

JobStatus = Literal[
    "applied",
    "under_review",
    "assessment",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "unknown",
]

AppliedDateSource = Literal[
    "explicit_in_email",
    "email_received_date",
    "unknown",
]


@dataclass(frozen=True)
class GmailMessage:
    message_id: str
    thread_id: str
    gmail_rfc822_message_id: str | None
    subject: str
    sender: str
    recipient: str
    received_at: datetime
    snippet: str
    body_text: str
    raw_headers: dict[str, str]

    @property
    def combined_text(self) -> str:
        return "\n".join(
            part
            for part in (
                self.subject.strip(),
                self.sender.strip(),
                self.snippet.strip(),
                self.body_text.strip(),
            )
            if part
        )


class JobEmailExtraction(BaseModel):
    is_job_related: bool = Field(
        description="True only when the email is about a job application or recruiting workflow."
    )
    company_name: str | None = Field(
        default=None,
        description="Employer or hiring company name. Leave null if not inferable.",
    )
    role_title: str | None = Field(
        default=None,
        description="Job title or role name if present.",
    )
    applied_date: str | None = Field(
        default=None,
        description="Application date in YYYY-MM-DD format if known.",
    )
    applied_date_source: AppliedDateSource = Field(
        default="unknown",
        description="How the applied date was determined.",
    )
    status: JobStatus = Field(
        default="unknown",
        description="Current application status from the email.",
    )
    status_details: str | None = Field(
        default=None,
        description="Short detail such as recruiter screen, phone interview, or OA.",
    )
    notes: str | None = Field(
        default=None,
        description="Very short summary of the email.",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence score between 0 and 1.",
    )
    needs_review: bool = Field(
        default=False,
        description="True when the email looks job-related but important fields are uncertain.",
    )

    @field_validator("company_name", "role_title", "status_details", "notes")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None

    @field_validator("applied_date")
    @classmethod
    def validate_applied_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        datetime.strptime(value, "%Y-%m-%d")
        return value


@dataclass
class RunStats:
    days_processed: int = 0
    messages_scanned: int = 0
    candidate_messages: int = 0
    job_emails_logged: int = 0
    applications_created: int = 0
    applications_updated: int = 0
    skipped_duplicates: int = 0
    errors: int = 0

