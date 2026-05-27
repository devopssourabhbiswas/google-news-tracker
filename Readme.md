# Google News Scale-up Tracker

This project fetches startup/scale-up news from Google News RSS, uses an LLM to classify relevant company events, and writes the results into a Notion database.

You can run it with:
- `scaleup_tracker_gemini.py` (Gemini 2.5 Flash)
- `scaleup_tracker_deepseek.py` (DeepSeek chat model)

---

## 1) What This Project Does

For a target date, the script:
1. Pulls Google News RSS articles for startup growth/funding queries in India.
2. Classifies each article for relevance (funding, expansion, hiring, pivot).
3. Extracts company/event metadata.
4. Pushes relevant entries into your Notion database.

---

## 2) Prerequisites

- Python `3.10+` (you are already using `3.12`, which is great)
- A Notion integration token and database ID
- API key(s):
  - Gemini: `GEMINI_API_KEY` (plus optional `GEMINI_API_KEY_FALLBACK`)
  - DeepSeek: `DEEPSEEK_API_KEY`

---

## 3) Clone / Open Project

```bash
cd ~/devops-projs/google-news-tracker
```

---

## 4) Create and Activate Virtual Environment

Using `uv` (recommended):

```bash
uv venv venv-p3.12 --python 3.12
source venv-p3.12/bin/activate
```

Important:
- Use `source venv-p3.12/bin/activate`
- Do **not** run `venv-p3.12/bin/activate` directly
- Do **not** use `sudo` for activation

If activation worked, your shell prompt starts with `(venv-p3.12)`.

---

## 5) Install Dependencies

```bash
pip install -r requirements.txt
```

---

## 6) Configure Environment Variables

Create your local env file from the template:

```bash
cp env-example .env
```

Edit `.env` and fill real values:

```env
# DeepSeek
DEEPSEEK_API_KEY=your_deepseek_api_key_here

# Gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_API_KEY_FALLBACK=your_second_gemini_api_key_here

# Notion
NOTION_API_KEY=your_notion_integration_token_here
NOTION_DATABASE_ID=your_notion_database_id_here
```

Notes:
- `GEMINI_API_KEY_FALLBACK` is optional but recommended for better resilience.
- Both scripts auto-load `.env` from the project directory.

---

## 7) Notion Setup (Required)

1. Create a Notion integration in Notion settings.
2. Copy the integration token into `NOTION_API_KEY`.
3. Create/open your target Notion database.
4. Share the database with your integration (very important).
5. Copy database ID into `NOTION_DATABASE_ID`.

Expected database properties used by the script:
- `Company` (title)
- `Sector` (rich_text)
- `Event` (select)
- `Funding Round` (rich_text)
- `Amount` (rich_text)
- `Hiring Likelihood` (select)
- `Source` (rich_text)
- `Article URL` (url)
- `Detected On` (date)
- `Notes` (rich_text)

---

## 8) Run the Scripts

Run for today:

```bash
python scaleup_tracker_gemini.py
```

or

```bash
python scaleup_tracker_deepseek.py
```

Run for a specific date (`YYYY-MM-DD`):

```bash
python scaleup_tracker_gemini.py 2026-05-26
```

```bash
python scaleup_tracker_deepseek.py 2026-05-26
```

---

## 9) Gemini Failover Behavior

`scaleup_tracker_gemini.py` supports two-key failover:
- Primary: `GEMINI_API_KEY`
- Secondary: `GEMINI_API_KEY_FALLBACK`

On rate-limit (`429`):
1. The current key is put on cooldown for the retry duration.
2. The script switches to the other key.
3. If both keys are cooling down, it waits and resumes automatically.
4. The run continues instead of crashing.

---

## 10) Common Issues and Fixes

### A) `Permission denied` while activating venv

Use:

```bash
source venv-p3.12/bin/activate
```

Do not execute activation script directly.

### B) `python: command not found`

Use:

```bash
python3 --version
python3 scaleup_tracker_gemini.py 2026-05-26
```

### C) Gemini `429 RESOURCE_EXHAUSTED`

- Add `GEMINI_API_KEY_FALLBACK` in `.env`
- Re-run script
- Free-tier can still be slow; retries/cooldowns are expected

### D) `0 unique articles retrieved`

This was fixed by date-range handling (`after:<date> before:<next_date>`).  
If you still get zero results, try a different date.

### E) Notion write failures

Check:
- `NOTION_API_KEY` is valid
- Integration has access to the database
- `NOTION_DATABASE_ID` is correct
- Database property names match expected names

---

## 11) Deactivate Virtual Environment

When done:

```bash
deactivate
```

---

## 12) Project Files

- `scaleup_tracker_gemini.py` → Gemini pipeline with retry/failover
- `scaleup_tracker_deepseek.py` → DeepSeek pipeline
- `requirements.txt` → Python dependencies
- `env-example` → Environment variable template
- `.env` → Local secrets (do not commit)
