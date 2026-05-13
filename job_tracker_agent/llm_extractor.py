from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from job_tracker_agent.config import Settings
from job_tracker_agent.models import GmailMessage, JobEmailExtraction

MAX_EMAIL_BODY_CHARS = 3000

EXTRACTION_INSTRUCTIONS = """
You extract structured job-application data from Gmail messages.

Rules:
- Return is_job_related=false if the email is not about a job application, recruiting process, interview, assessment, rejection, withdrawal, or offer.
- company_name should be the employer or hiring company, not the applicant tracking platform, unless the employer cannot be determined.
- role_title should be short and cleaned up.
- applied_date must be YYYY-MM-DD if present.
- If the email is clearly an application confirmation but does not state the application date explicitly, you may use the email_received_date as applied_date and set applied_date_source=email_received_date.
- If the application date is not knowable, leave applied_date null and use applied_date_source=unknown.
- Map status to one of: applied, under_review, assessment, interview, offer, rejected, withdrawn, unknown.
- Do not invent company names, dates, or titles.
- Keep notes short.
- Set needs_review=true if the email seems relevant but key fields are uncertain.
""".strip()


class LLMExtractor:
    def __init__(self, settings: Settings) -> None:
        self._provider = settings.llm_provider
        self._model = settings.llm_model
        self._timeout_seconds = settings.llm_timeout_seconds
        self._ollama_base_url = settings.ollama_base_url
        self._openai_client: Any | None = None

        if self._provider == "openai":
            if not settings.openai_api_key:
                raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
            from openai import OpenAI

            self._openai_client = OpenAI(
                api_key=settings.openai_api_key,
                timeout=self._timeout_seconds,
            )
        elif self._provider != "ollama":
            raise ValueError(
                f"Unsupported LLM provider '{self._provider}'. Use 'ollama' or 'openai'."
            )

    def extract(self, message: GmailMessage) -> JobEmailExtraction:
        if self._provider == "ollama":
            return self._extract_with_ollama(message)
        return self._extract_with_openai(message)

    def _extract_with_ollama(self, message: GmailMessage) -> JobEmailExtraction:
        prompt = self._build_prompt(message, include_schema=True)
        schema = JobEmailExtraction.model_json_schema()
        payload = {
            "model": self._model,
            "stream": False,
            "think": False,
            "messages": [
                {"role": "system", "content": EXTRACTION_INSTRUCTIONS},
                {"role": "user", "content": prompt},
            ],
            "format": schema,
            "options": {
                "temperature": 0,
            },
        }
        body = json.dumps(payload).encode("utf-8")
        request = Request(
            url=f"{self._ollama_base_url}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Ollama API error: {exc.code} {details}") from exc
        except URLError as exc:
            raise RuntimeError(
                "Could not reach Ollama at "
                f"{self._ollama_base_url}. Is Ollama installed and running?"
            ) from exc

        content = ((raw.get("message") or {}).get("content")) or ""
        if not content:
            raise RuntimeError("Ollama returned an empty response.")

        return JobEmailExtraction.model_validate_json(content)

    def _extract_with_openai(self, message: GmailMessage) -> JobEmailExtraction:
        prompt = self._build_prompt(message, include_schema=False)
        assert self._openai_client is not None

        responses_resource = getattr(self._openai_client, "responses", None)
        if responses_resource is not None and hasattr(responses_resource, "parse"):
            response = self._openai_client.responses.parse(
                model=self._model,
                instructions=EXTRACTION_INSTRUCTIONS,
                input=prompt,
                text_format=JobEmailExtraction,
                temperature=0,
            )
            parsed = response.output_parsed
        else:
            completion = self._openai_client.chat.completions.parse(
                model=self._model,
                messages=[
                    {"role": "system", "content": EXTRACTION_INSTRUCTIONS},
                    {"role": "user", "content": prompt},
                ],
                response_format=JobEmailExtraction,
                temperature=0,
            )
            parsed = completion.choices[0].message.parsed

        if parsed is None:
            raise RuntimeError("OpenAI did not return a parsed extraction.")

        return parsed

    def _build_prompt(self, message: GmailMessage, include_schema: bool) -> str:
        body = message.body_text.strip()
        if len(body) > MAX_EMAIL_BODY_CHARS:
            body = body[:MAX_EMAIL_BODY_CHARS]

        prompt = (
            "Extract job tracking data from this email.\n\n"
            f"email_received_date: {message.received_at.date().isoformat()}\n"
            f"received_at_utc: {message.received_at.isoformat()}\n"
            f"from: {message.sender}\n"
            f"to: {message.recipient}\n"
            f"subject: {message.subject}\n"
            f"snippet: {message.snippet}\n"
            "body:\n"
            f"{body}\n"
        )

        if include_schema:
            schema = json.dumps(JobEmailExtraction.model_json_schema(), ensure_ascii=True)
            prompt += (
                "\nReturn only JSON that matches this schema exactly:\n"
                f"{schema}\n"
            )

        return prompt
