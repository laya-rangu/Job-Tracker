from __future__ import annotations

import base64
from datetime import date, datetime, timedelta, timezone
from email.utils import parseaddr
from html import unescape
from html.parser import HTMLParser
from typing import Any, Iterable

from googleapiclient.discovery import Resource

from job_tracker_agent.models import GmailMessage

JOB_SIGNAL_KEYWORDS = (
    "application",
    "applied",
    "applicant",
    "candidate",
    "career",
    "careers",
    "greenhouse",
    "hiring",
    "interview",
    "job",
    "lever",
    "recruiter",
    "recruiting",
    "smartrecruiters",
    "talent acquisition",
    "thank you for applying",
    "thanks for applying",
    "under review",
    "assessment",
    "workday",
    "we received your application",
    "no longer under consideration",
    "offer",
    "background check",
)

JOB_SIGNAL_DOMAINS = (
    "greenhouse.io",
    "lever.co",
    "myworkday.com",
    "smartrecruiters.com",
    "icims.com",
    "ashbyhq.com",
    "workablemail.com",
)

JOB_RECOMMENDATION_SUBJECT_PATTERNS = (
    "apply now",
    "jobs in ",
    " jobs in",
    "recommended jobs",
    "for you",
    "job alert",
    "maximize your time",
)


class GmailClient:
    def __init__(self, service: Resource, base_query: str = "") -> None:
        self._service = service
        self._base_query = base_query.strip()

    def list_messages_for_day(
        self,
        target_day: date,
        max_results: int,
    ) -> list[dict[str, str]]:
        query = build_day_query(target_day, self._base_query)
        collected: list[dict[str, str]] = []
        page_token: str | None = None

        while len(collected) < max_results:
            batch_size = min(500, max_results - len(collected))
            response = (
                self._service.users()
                .messages()
                .list(
                    userId="me",
                    q=query,
                    maxResults=batch_size,
                    pageToken=page_token,
                )
                .execute()
            )
            collected.extend(response.get("messages", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return collected

    def get_message(self, message_id: str) -> GmailMessage:
        raw_message = (
            self._service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        return parse_gmail_message(raw_message)


def build_day_query(target_day: date, base_query: str = "") -> str:
    next_day = target_day + timedelta(days=1)
    parts = [
        base_query.strip(),
        f"after:{target_day.strftime('%Y/%m/%d')}",
        f"before:{next_day.strftime('%Y/%m/%d')}",
    ]
    return " ".join(part for part in parts if part)


def parse_gmail_message(raw_message: dict[str, Any]) -> GmailMessage:
    payload = raw_message.get("payload", {})
    headers = _headers_to_dict(payload.get("headers", []))
    body_text = _extract_message_text(payload)

    internal_date_ms = int(raw_message["internalDate"])
    received_at = datetime.fromtimestamp(
        internal_date_ms / 1000,
        tz=timezone.utc,
    )

    return GmailMessage(
        message_id=raw_message["id"],
        thread_id=raw_message["threadId"],
        gmail_rfc822_message_id=headers.get("Message-Id"),
        subject=headers.get("Subject", ""),
        sender=headers.get("From", ""),
        recipient=headers.get("To", ""),
        received_at=received_at,
        snippet=raw_message.get("snippet", "") or "",
        body_text=body_text,
        raw_headers=headers,
    )


def likely_job_email(message: GmailMessage) -> bool:
    sender_address = parseaddr(message.sender)[1].lower()
    sender_domain = sender_address.split("@")[-1] if "@" in sender_address else ""
    subject = message.subject.lower()

    if _looks_like_job_recommendation_email(sender_address, sender_domain, subject):
        return False

    if any(domain in sender_domain for domain in JOB_SIGNAL_DOMAINS):
        return True

    haystack = message.combined_text.lower()
    return any(keyword in haystack for keyword in JOB_SIGNAL_KEYWORDS)


def _looks_like_job_recommendation_email(
    sender_address: str,
    sender_domain: str,
    subject: str,
) -> bool:
    sender_is_linkedin = sender_domain.endswith("linkedin.com")
    sender_is_glassdoor = sender_domain.endswith("glassdoor.com")

    if sender_is_linkedin and any(pattern in subject for pattern in JOB_RECOMMENDATION_SUBJECT_PATTERNS):
        return True

    if sender_is_glassdoor and any(pattern in subject for pattern in JOB_RECOMMENDATION_SUBJECT_PATTERNS):
        return True

    return False


def _headers_to_dict(headers: Iterable[dict[str, str]]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for header in headers:
        name = header.get("name")
        value = header.get("value")
        if name and value is not None:
            normalized[name] = value
    return normalized


def _extract_message_text(payload: dict[str, Any]) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for mime_type, data in _walk_payload_bodies(payload):
        if not data:
            continue
        decoded = _decode_gmail_body(data)
        if not decoded.strip():
            continue
        if mime_type == "text/plain":
            plain_parts.append(decoded)
        elif mime_type == "text/html":
            html_parts.append(decoded)

    if plain_parts:
        return "\n\n".join(plain_parts).strip()
    if html_parts:
        return "\n\n".join(_html_to_text(part) for part in html_parts).strip()
    return ""


def _walk_payload_bodies(payload: dict[str, Any]) -> Iterable[tuple[str, str]]:
    mime_type = payload.get("mimeType", "")
    body = payload.get("body", {}) or {}
    data = body.get("data")

    if mime_type in {"text/plain", "text/html"} and data:
        yield mime_type, data

    for part in payload.get("parts", []) or []:
        yield from _walk_payload_bodies(part)


def _decode_gmail_body(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    decoded = base64.urlsafe_b64decode(padded.encode("utf-8"))
    return decoded.decode("utf-8", errors="replace")


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []

    def handle_data(self, data: str) -> None:
        self._chunks.append(data)

    def get_text(self) -> str:
        return " ".join(chunk.strip() for chunk in self._chunks if chunk.strip())


def _html_to_text(raw_html: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    return unescape(parser.get_text())
