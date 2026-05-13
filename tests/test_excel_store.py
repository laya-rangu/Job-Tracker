from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from job_tracker_agent.excel_store import ExcelTrackerStore, build_application_key
from job_tracker_agent.models import GmailMessage, JobEmailExtraction


class ExcelStoreTests(unittest.TestCase):
    def test_record_email_creates_then_updates_application(self) -> None:
        with TemporaryDirectory() as tmp:
            workbook_path = Path(tmp) / "job_tracker.xlsx"
            store = ExcelTrackerStore(workbook_path)

            first_message = GmailMessage(
                message_id="msg-1",
                thread_id="thread-1",
                gmail_rfc822_message_id="<1@example.com>",
                subject="Thanks for applying to Example Corp",
                sender="jobs@example.com",
                recipient="me@example.com",
                received_at=datetime(2026, 5, 10, 14, 0, tzinfo=timezone.utc),
                snippet="We received your application.",
                body_text="Thank you for applying to the Software Engineer role.",
                raw_headers={},
            )
            first_extraction = JobEmailExtraction(
                is_job_related=True,
                company_name="Example Corp",
                role_title="Software Engineer",
                applied_date="2026-05-10",
                applied_date_source="email_received_date",
                status="applied",
                status_details=None,
                notes="Application received",
                confidence=0.88,
                needs_review=False,
            )

            first_result = store.record_email(first_message, first_extraction)
            self.assertTrue(first_result.created_application)
            self.assertTrue(first_result.logged_email)

            second_message = GmailMessage(
                message_id="msg-2",
                thread_id="thread-1",
                gmail_rfc822_message_id="<2@example.com>",
                subject="Interview request from Example Corp",
                sender="recruiter@example.com",
                recipient="me@example.com",
                received_at=datetime(2026, 5, 12, 15, 0, tzinfo=timezone.utc),
                snippet="We would like to schedule an interview.",
                body_text="Please select a time for your interview.",
                raw_headers={},
            )
            second_extraction = JobEmailExtraction(
                is_job_related=True,
                company_name="Example Corp",
                role_title="Software Engineer",
                applied_date=None,
                applied_date_source="unknown",
                status="interview",
                status_details="Recruiter interview",
                notes="Interview scheduling",
                confidence=0.95,
                needs_review=False,
            )

            second_result = store.record_email(second_message, second_extraction)
            self.assertTrue(second_result.updated_application)
            store.save()

            reloaded = ExcelTrackerStore(workbook_path)
            self.assertTrue(reloaded.has_logged_message("msg-1"))
            self.assertTrue(reloaded.has_logged_message("msg-2"))

    def test_build_application_key_prefers_company_role_and_date(self) -> None:
        message = GmailMessage(
            message_id="msg-3",
            thread_id="thread-2",
            gmail_rfc822_message_id=None,
            subject="Subject",
            sender="sender@example.com",
            recipient="me@example.com",
            received_at=datetime(2026, 5, 10, 14, 0, tzinfo=timezone.utc),
            snippet="",
            body_text="",
            raw_headers={},
        )
        extraction = JobEmailExtraction(
            is_job_related=True,
            company_name="Example Corp",
            role_title="Data Analyst",
            applied_date="2026-05-10",
            applied_date_source="explicit_in_email",
            status="applied",
            status_details=None,
            notes=None,
            confidence=0.9,
            needs_review=False,
        )

        self.assertEqual(
            build_application_key(message, extraction),
            "example_corp|data_analyst|2026-05-10",
        )


if __name__ == "__main__":
    unittest.main()
