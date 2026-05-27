"""
Scale-up Job Hunt Tracker — Gemini Edition
-------------------------------------------
Fetches Indian scale-up news from Google News RSS for a specific date,
classifies articles using Gemini 2.5 Flash, and pushes results to Notion.

Setup:
    pip install feedparser requests google-genai notion-client

Required environment variables:
    GEMINI_API_KEY      - Your Gemini API key (aistudio.google.com)
    GEMINI_API_KEY_FALLBACK - Optional second Gemini key for failover
    NOTION_API_KEY      - Notion integration token
    NOTION_DATABASE_ID  - Target Notion database ID

Usage:
    # Run for today
    python scaleup_tracker_gemini.py

    # Run for a specific date
    python scaleup_tracker_gemini.py 2026-05-28
"""

import os
import sys
import json
import time
import re
import urllib.parse
import feedparser
import requests
from pathlib import Path
from datetime import date, datetime, timezone
from dotenv import load_dotenv
load_dotenv(dotenv_path=Path(__file__).resolve().with_name(".env"))
from google import genai
from google.genai import errors as genai_errors
from notion_client import Client as NotionClient

# ── Clients ───────────────────────────────────────────────────────────────────
notion        = NotionClient(auth=os.environ["NOTION_API_KEY"])
NOTION_DB     = os.environ["NOTION_DATABASE_ID"]

GEMINI_MODEL  = "gemini-2.5-flash"
MAX_RETRIES   = 4
DEFAULT_BACKOFF_SECONDS = 20

# ── Config ────────────────────────────────────────────────────────────────────
INDIA_CITIES = "India OR Bangalore OR Bengaluru OR Mumbai OR Pune OR Hyderabad OR Delhi"

RSS_QUERIES = [
    f'("series A" OR "series B" OR "series C") AND ({INDIA_CITIES})',
    f'("raises funding" OR "secures funding") AND startup AND ({INDIA_CITIES})',
    f'("expansion" OR "scaling up" OR "doubles workforce") AND startup AND ({INDIA_CITIES})',
    f'("new round" OR "growth stage") AND tech AND ({INDIA_CITIES})',
]

CLASSIFY_PROMPT = """You are an analyst helping a DevOps/Cloud engineer find job opportunities.

Given a news article title and snippet, determine if this article is about a private
Indian startup or growth-stage tech company that has recently:
- Secured a funding round (Seed, Series A/B/C/D)
- Announced significant expansion (new offices, new markets, new products)
- Announced mass hiring or headcount growth
- Made a major strategic pivot

Respond ONLY with a valid JSON object — no explanation, no markdown:
{
  "is_relevant": true or false,
  "company_name": "Company name or null",
  "sector": "e.g. Fintech / SaaS / Logistics / Healthtech / etc., or null",
  "event_type": "Funding / Expansion / Hiring / Pivot or null",
  "funding_round": "e.g. Series B or null",
  "estimated_amount": "e.g. $10M or null",
  "hiring_likelihood": "High / Medium / Low",
  "reason": "One sentence explanation"
}

hiring_likelihood for DevOps/Cloud roles:
- High: funding round announced, fast-growing infra/cloud-heavy sector, B2B SaaS, fintech
- Medium: expansion announced but sector unclear
- Low: consumer app, non-tech sector, or late-stage/IPO news
"""


# ── Date filter ───────────────────────────────────────────────────────────────
def get_date_filter(target_date: date) -> str:
    """Returns Google News date range filter for a full day."""
    date_str = target_date.strftime("%Y-%m-%d")
    next_day_str = (target_date.fromordinal(target_date.toordinal() + 1)).strftime("%Y-%m-%d")
    return f"after:{date_str} before:{next_day_str}"


# ── Step 1: Fetch RSS ─────────────────────────────────────────────────────────
def fetch_articles(target_date: date) -> list[dict]:
    seen_links  = set()
    articles    = []
    date_filter = get_date_filter(target_date)

    print(f"[Fetch] Date filter: {date_filter}")

    for query in RSS_QUERIES:
        filtered_query = f"{query} {date_filter}"
        encoded        = urllib.parse.quote_plus(filtered_query)
        url            = f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
        feed           = feedparser.parse(url)

        for entry in feed.entries:
            if entry.link in seen_links:
                continue
            seen_links.add(entry.link)

            articles.append({
                "title":     entry.title,
                "link":      entry.link,
                "published": entry.get("published", ""),
                "snippet":   entry.get("summary", "")[:500],
                "source":    entry.source.title if hasattr(entry, "source") else "Unknown",
            })

    print(f"[Fetch] {len(articles)} unique articles retrieved.")
    return articles


# ── Step 2: Resolve real URL ──────────────────────────────────────────────────
def resolve_url(google_redirect_url: str) -> str:
    try:
        r = requests.head(google_redirect_url, allow_redirects=True, timeout=8)
        return r.url
    except Exception:
        return google_redirect_url


def _extract_retry_seconds(error_message: str, default: int = 20) -> int:
    """Extract retry seconds from API error text, fallback to default."""
    match = re.search(r"retry in\s+([0-9]+(?:\.[0-9]+)?)s", error_message, flags=re.IGNORECASE)
    if not match:
        return default
    return max(1, int(float(match.group(1))) + 1)


def _mask_key(api_key: str) -> str:
    if len(api_key) <= 8:
        return "***"
    return f"{api_key[:4]}...{api_key[-4:]}"


def _build_gemini_clients() -> list[dict]:
    keys = [os.environ["GEMINI_API_KEY"]]
    fallback = os.environ.get("GEMINI_API_KEY_FALLBACK", "").strip()
    if fallback:
        keys.append(fallback)

    clients = []
    for i, key in enumerate(keys, start=1):
        clients.append({
            "label": f"key{i}({_mask_key(key)})",
            "client": genai.Client(api_key=key),
            "cooldown_until": 0.0,
        })
    return clients


GEMINI_CLIENTS = _build_gemini_clients()
ACTIVE_CLIENT_INDEX = 0


def _get_next_available_client() -> dict:
    global ACTIVE_CLIENT_INDEX
    now = time.time()

    for offset in range(len(GEMINI_CLIENTS)):
        idx = (ACTIVE_CLIENT_INDEX + offset) % len(GEMINI_CLIENTS)
        candidate = GEMINI_CLIENTS[idx]
        if candidate["cooldown_until"] <= now:
            ACTIVE_CLIENT_INDEX = (idx + 1) % len(GEMINI_CLIENTS)
            return candidate

    # All keys are cooling down; wait until earliest key becomes available.
    earliest = min(GEMINI_CLIENTS, key=lambda c: c["cooldown_until"])
    wait_seconds = max(1, int(earliest["cooldown_until"] - now) + 1)
    print(f"  [Classify] All Gemini keys cooling down. Sleeping {wait_seconds}s...")
    time.sleep(wait_seconds)
    return _get_next_available_client()


# ── Step 3: Classify with Gemini ─────────────────────────────────────────────
def classify_article(article: dict) -> dict | None:
    user_message = f"Title: {article['title']}\nSnippet: {article['snippet']}"
    full_prompt  = f"{CLASSIFY_PROMPT}\n\n{user_message}"

    total_attempts = MAX_RETRIES * len(GEMINI_CLIENTS)
    for attempt in range(1, total_attempts + 1):
        active = _get_next_available_client()
        try:
            response = active["client"].models.generate_content(
                model=GEMINI_MODEL,
                contents=full_prompt,
            )
            break
        except genai_errors.ClientError as exc:
            status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            if status_code == 429 and attempt < total_attempts:
                wait_seconds = _extract_retry_seconds(str(exc), default=DEFAULT_BACKOFF_SECONDS)
                active["cooldown_until"] = time.time() + wait_seconds
                print(
                    f"  [Classify] Rate limited on {active['label']} (429). "
                    f"Cooling key for {wait_seconds}s, trying another key "
                    f"(attempt {attempt}/{total_attempts})..."
                )
                continue
            print(f"  [Classify] API error on {active['label']} for: {article['title'][:60]} | {exc}")
            return None
        except Exception as exc:
            print(f"  [Classify] Unexpected error on {active['label']} for: {article['title'][:60]} | {exc}")
            return None
    else:
        return None

    raw = response.text.strip()
    raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  [Classify] JSON parse failed for: {article['title'][:60]}")
        return None

    if not result.get("is_relevant"):
        return None

    return result


# ── Step 4: Push to Notion ────────────────────────────────────────────────────
def push_to_notion(article: dict, classification: dict) -> None:
    real_url = resolve_url(article["link"])

    notion.pages.create(
        parent={"database_id": NOTION_DB},
        properties={
            "Company": {
                "title": [{"text": {"content": classification.get("company_name") or "Unknown"}}]
            },
            "Sector": {
                "rich_text": [{"text": {"content": classification.get("sector") or ""}}]
            },
            "Event": {
                "select": {"name": classification.get("event_type") or "Other"}
            },
            "Funding Round": {
                "rich_text": [{"text": {"content": classification.get("funding_round") or ""}}]
            },
            "Amount": {
                "rich_text": [{"text": {"content": classification.get("estimated_amount") or ""}}]
            },
            "Hiring Likelihood": {
                "select": {"name": classification.get("hiring_likelihood") or "Medium"}
            },
            "Source": {
                "rich_text": [{"text": {"content": article.get("source") or ""}}]
            },
            "Article URL": {
                "url": real_url
            },
            "Detected On": {
                "date": {"start": datetime.now(timezone.utc).isoformat()}
            },
            "Notes": {
                "rich_text": [{"text": {"content": classification.get("reason") or ""}}]
            },
        },
    )
    print(f"  [Notion] Added: {classification.get('company_name')} — {classification.get('event_type')}")


# ── Main ──────────────────────────────────────────────────────────────────────
def run():
    # Accept optional date argument: python script.py 2026-05-28
    if len(sys.argv) > 1:
        try:
            target_date = date.fromisoformat(sys.argv[1])
        except ValueError:
            print(f"❌ Invalid date format: {sys.argv[1]}. Use YYYY-MM-DD.")
            sys.exit(1)
    else:
        target_date = date.today()

    print("=" * 60)
    print("Scale-up Job Hunt Tracker  [Gemini 2.5 Flash]")
    print(f"Target date : {target_date.strftime('%d %b %Y')}")
    print(f"Run time    : {datetime.now().strftime('%Y-%m-%d %H:%M IST')}")
    print("=" * 60)

    articles = fetch_articles(target_date)
    pushed   = 0

    for article in articles:
        print(f"\n[Classify] {article['title'][:70]}...")
        classification = classify_article(article)

        if classification:
            push_to_notion(article, classification)
            pushed += 1
        else:
            print("  → Not relevant, skipped.")

    print(f"\n✅ Done. {pushed} companies added to Notion.")


if __name__ == "__main__":
    run()
