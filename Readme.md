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

### 7.1 Create Notion Integration (Get API Key)

1. Open Notion in browser.
2. Go to `Settings` -> `Connections` (or `Integrations` in some workspaces).
3. Click `Develop or manage integrations` (opens `https://www.notion.so/my-integrations`).
4. Click `+ New integration`.
5. Enter:
   - Name: `Google News Tracker`
   - Workspace: select your workspace
6. Click `Submit`.
7. Copy the `Internal Integration Token`.
8. Put it in `.env`:

```env
NOTION_API_KEY=secret_xxxxx
```

### 7.2 Create the Notion Database

1. In Notion, create a new page.
2. Type `/table` and select `Table - Full page`.
3. Name the database (example: `Scaleup Tracker`).
4. Create these properties exactly:

- `Company` -> `Title`
- `Sector` -> `Text`
- `Event` -> `Select`
- `Funding Round` -> `Text`
- `Amount` -> `Text`
- `Hiring Likelihood` -> `Select`
- `Source` -> `Text`
- `Article URL` -> `URL`
- `Detected On` -> `Date`
- `Notes` -> `Text`

Recommended select options:
- `Event`: `Funding`, `Expansion`, `Hiring`, `Pivot`, `Other`
- `Hiring Likelihood`: `High`, `Medium`, `Low`

### 7.3 Share Database with Integration

1. Open your database page.
2. Click `Share` (top-right).
3. Click `Invite`.
4. Search your integration name (`Google News Tracker`) and select it.
5. Grant access.

This step is mandatory. Without it, Notion API writes will fail.

### 7.4 Get Database ID

1. Open the database as a full page.
2. Copy the page URL.
3. Extract the database ID from the URL (32-char value, sometimes with dashes).
4. Set it in `.env`:

```env
NOTION_DATABASE_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

### 7.5 Final `.env` Notion Values

```env
NOTION_API_KEY=secret_xxxxx
NOTION_DATABASE_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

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
