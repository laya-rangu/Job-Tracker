from __future__ import annotations

from datetime import date
import unittest

from job_tracker_agent.excel_store import should_replace_status
from job_tracker_agent.pipeline import resolve_date_window
from job_tracker_agent.state_store import TrackerState


class PipelineHelperTests(unittest.TestCase):
    def test_resolve_date_window_uses_state_and_reprocesses_today(self) -> None:
        today = date(2026, 5, 13)
        state = TrackerState(last_completed_day="2026-05-13")
        start_day, end_day = resolve_date_window(
            today=today,
            state=state,
            explicit_since=None,
            explicit_until=None,
            default_days_back=30,
        )
        self.assertEqual(start_day, today)
        self.assertEqual(end_day, today)

    def test_should_replace_status_prefers_forward_progress(self) -> None:
        self.assertTrue(
            should_replace_status(
                "applied",
                "interview",
                "2026-05-10T00:00:00+00:00",
                "2026-05-12T00:00:00+00:00",
            )
        )
        self.assertFalse(
            should_replace_status(
                "interview",
                "under_review",
                "2026-05-12T00:00:00+00:00",
                "2026-05-13T00:00:00+00:00",
            )
        )


if __name__ == "__main__":
    unittest.main()
