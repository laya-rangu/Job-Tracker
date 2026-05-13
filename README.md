# Job Tracker AI Agent

This project reads Gmail day by day, extracts job-application details with a free local LLM through Ollama, and writes the results into a local Excel workbook.

## What it records

The main `Applications` sheet stores:

- company name
- role title
- applied date
- status
- latest email date
- sender
- notes
- confidence

It also keeps:

- an `Email Log` sheet with every job-related email that was processed
- a `Run History` sheet with each pipeline run
- a `state.json` file so the script knows where to resume

## Stack

- Python
- Gmail API with OAuth desktop login
- Ollama local API with structured JSON output
- `openpyxl` for `.xlsx`

## Project layout

```text
job_tracker_agent/
  __main__.py
  cli.py
  config.py
  excel_store.py
  gmail_auth.py
  gmail_client.py
  models.py
  llm_extractor.py
  pipeline.py
  state_store.py
credentials/
data/
scripts/
tests/
```

## 1. Prerequisites

- Python 3.10.7 or newer is recommended by the Gmail Python quickstart.
- A Google Cloud project with the Gmail API enabled.
- Ollama installed on Windows.
- One local model pulled into Ollama.

## 2. Google Cloud setup

1. Go to Google Cloud Console.
2. Create or choose a project.
3. Enable the Gmail API.
4. Configure the OAuth consent screen.
5. Create an OAuth Client ID for a Desktop app.
6. Download the JSON credentials file.
7. Save it here:

```text
credentials/credentials.json
```

## 3. Local setup

From this folder:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
```

Then edit `.env` if needed.

Recommended zero-cost defaults:

- `LLM_PROVIDER=ollama`
- `LLM_MODEL=qwen3:4b`
- `OLLAMA_BASE_URL=http://localhost:11434`

Install Ollama and pull the model:

```powershell
ollama pull qwen3:4b
```

Or use the helper script after your Python environment is ready:

```powershell
.\scripts\setup_free_local_windows.ps1
```

If your machine is stronger, these are good upgrades:

```powershell
ollama pull gemma4:e4b
ollama pull gpt-oss:20b
```

## 4. Initialize the workbook

```powershell
python -m job_tracker_agent init-workbook
```

This creates `data/job_tracker.xlsx` with the required sheets.

## 5. Verify configuration

```powershell
python -m job_tracker_agent doctor
```

This checks whether your `.env`, Gmail credentials, workbook path, and local Ollama server are in place.

## 6. Authorize Gmail

```powershell
python -m job_tracker_agent test-gmail --day 2026-05-13
```

The first time you run it, a browser window opens so you can sign in to Gmail and approve read-only access. A token is then stored at `credentials/token.json`.

If you do not have mail on that exact day, use another date or run:

```powershell
python -m job_tracker_agent test-gmail --day 2026-05-12
```

## 7. Backfill recent job emails

Example: process the last 30 days and write to Excel.

```powershell
python -m job_tracker_agent run --days-back 30
```

Dry run without writing:

```powershell
python -m job_tracker_agent run --days-back 30 --dry-run
```

Specific day range:

```powershell
python -m job_tracker_agent run --since 2026-04-01 --until 2026-04-30
```

## 8. Daily runs

After the first backfill, you can run it daily:

```powershell
python -m job_tracker_agent run
```

The agent resumes from the last completed day in `data/state.json`. If you re-run on the same day, it will scan the current day again and avoid duplicating already logged job emails.

## 9. Excel sheets

### Applications

One row per tracked application, updated as newer emails arrive.

### Email Log

One row per relevant Gmail message, useful for auditing what changed the application record.

### Run History

One row per pipeline run, including counts and error totals.

## 10. Status mapping

The extractor maps emails into one of these statuses:

- `applied`
- `under_review`
- `assessment`
- `interview`
- `offer`
- `rejected`
- `withdrawn`
- `unknown`

## 11. Important behavior

- The script processes Gmail day by day using Gmail search queries like `after:YYYY/MM/DD before:YYYY/MM/DD`.
- It uses a lightweight keyword filter before sending an email to the local model, to reduce latency.
- The model is instructed not to invent missing data.
- If an application date is not explicit but the email is clearly a submission confirmation, the email's received date can be used and marked as `email_received_date`.

## 12. Common commands

```powershell
python -m job_tracker_agent doctor
python -m job_tracker_agent init-workbook
python -m job_tracker_agent test-gmail --day 2026-05-13
python -m job_tracker_agent run --days-back 30
python -m job_tracker_agent run --dry-run
```

## 13. Notes

- This project uses a local Excel workbook, not Google Docs.
- If you later want cloud sharing, the natural upgrade path is Google Sheets.
- Some job emails come from platforms like Workday, Greenhouse, Lever, or SmartRecruiters. The model tries to identify the employer, not just the platform.
- If you want a paid cloud fallback later, you can still set `LLM_PROVIDER=openai` and add `OPENAI_API_KEY`.

## 14. Push to GitHub

This folder currently sits inside a larger Git repository on your machine. If you want to publish only this project, create a separate Git repository inside `JobTracking`.

Files that should not be committed are already ignored:

- `.env`
- `.venv/`
- `credentials/*.json`
- `data/job_tracker.xlsx`
- `data/state.json`
- Python cache and local editor files

### GitHub steps

1. Create a new empty GitHub repository in your browser. Do not add a README, `.gitignore`, or license there.
2. From this project folder, run:

```powershell
Set-Location C:\Users\LAYARANGU\Downloads\JobTracking
git init
git branch -M main
git add .
git status
git commit -m "Initial commit: Gmail job tracker AI agent"
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

### If you want to confirm ignored files before pushing

```powershell
git status --short
```

You should not see:

- `.env`
- `credentials/credentials.json`
- `credentials/token.json`
- `data/job_tracker.xlsx`
- `data/state.json`

### If you already created a remote and need to replace it

```powershell
git remote remove origin
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```
