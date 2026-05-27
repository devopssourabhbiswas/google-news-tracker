"""
Scale-up Job Hunt Tracker — DeepSeek Edition
----------------------------------------------
Fetches Indian scale-up news from Google News RSS for a specific date,
classifies articles using DeepSeek, and pushes results to Notion.

Setup:
    pip install feedparser requests openai notion-client

Required environment variables:
    DEEPSEEK_API_KEY    - Your DeepSeek API key (platform.deepseek.com)
    NOTION_API_KEY      - Notion integration token
    NOTION_DATABASE_ID  - Target Notion database ID

Usage:
    # Run for today
    python scaleup_tracker_deepseek.py

    # Run for a specific date
    python scaleup_tracker_deepseek.py 2026-05-28
"""

import os
import sys
import json
import urllib.parse
import feedparser
import requests
from pathlib import Path
from datetime import date, datetime, timezone
from dotenv import load_dotenv
load_dotenv(dotenv_path=Path(__file__).resolve().with_name(".env"))
from openai import OpenAI
from notion_client import Client as NotionClient

# ── Clients ───────────────────────────────────────────────────────────────────
deepseek = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com"
)
notion   = NotionClient(auth=os.environ["NOTION_API_KEY"])
NOTION_DB = os.environ["NOTION_DATABASE_ID"]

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


# ── Step 3: Classify with DeepSeek ───────────────────────────────────────────
def classify_article(article: dict) -> dict | None:
    user_message = f"Title: {article['title']}\nSnippet: {article['snippet']}"

    response = deepseek.chat.completions.create(
        model="deepseek-chat",
        max_tokens=400,
        messages=[
            {"role": "system", "content": CLASSIFY_PROMPT},
            {"role": "user",   "content": user_message},
        ]
    )

    raw = response.choices[0].message.content.strip()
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
    print("Scale-up Job Hunt Tracker  [DeepSeek]")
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
