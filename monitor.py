#!/usr/bin/env python3
"""
FreelanceYard Job Monitor
=========================
Monitors https://freelanceyard.com/en/jobs for new job postings
and sends email + Telegram notifications when new jobs are detected.

Author: Generated for portfolio use
License: MIT
"""

# ─────────────────────────────────────────────
#  CONFIGURATION  ← Edit these values only
# ─────────────────────────────────────────────

EMAIL_ADDRESS      = "your_gmail@gmail.com"        # Your Gmail address
EMAIL_PASSWORD     = "xxxx xxxx xxxx xxxx"          # Gmail App Password (16 chars)
RECEIVER_EMAIL     = "receiver@example.com"         # Where to send alerts

TELEGRAM_ENABLED   = False                          # Set True to enable Telegram
TELEGRAM_BOT_TOKEN = "123456789:AABBCCDDEEFFaabbccddeeff"  # From @BotFather
TELEGRAM_CHAT_ID   = "123456789"                   # Your chat ID

CHECK_INTERVAL_MINUTES = 15                         # How often to check (minutes)

# Filter: leave empty [] to receive ALL jobs.
# Add keywords to receive ONLY matching jobs (case-insensitive, partial match).
CATEGORY_FILTER = []
# Example:
# CATEGORY_FILTER = ["python", "data analysis", "sql", "power bi", "ai", "machine learning"]

# ─────────────────────────────────────────────
#  SCRAPING SELECTORS
#  Update these if the website structure changes
# ─────────────────────────────────────────────

JOBS_URL = "https://freelanceyard.com/en/jobs"

# CSS selectors for job listings — update if site layout changes
SELECTORS = {
    # Container holding all job cards (try multiple fallbacks)
    "job_cards": [
        "article.job",
        "div.job-card",
        "div.job-item",
        "li.job-listing",
        "div[class*='job']",
        "article",
    ],
    # Fields within each card
    "title":    ["h2 a", "h3 a", ".job-title a", ".title a", "a.job-link", "h2", "h3"],
    "company":  [".company", ".client", ".employer", "span[class*='company']", "span[class*='client']"],
    "category": [".category", ".tag", "span[class*='category']", "a[class*='category']"],
    "budget":   [".budget", ".price", ".salary", "span[class*='budget']", "span[class*='price']"],
    "date":     ["time", ".date", ".posted", "span[class*='date']", "span[class*='time']"],
    "url":      ["h2 a", "h3 a", ".job-title a", "a.job-link", "a[href*='/job']"],
}

# ─────────────────────────────────────────────
#  IMPORTS & SETUP
# ─────────────────────────────────────────────

import os
import re
import sys
import json
import time
import logging
import smtplib
import hashlib
import traceback
import urllib.parse
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# Selenium imports (used as fallback if BS4 fails due to JS rendering)
SELENIUM_AVAILABLE = False
try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    SELENIUM_AVAILABLE = True
except ImportError:
    pass  # Selenium is optional; will fall back gracefully

# ─────────────────────────────────────────────
#  LOGGING SETUP
# ─────────────────────────────────────────────

LOG_FILE = "freelanceyard_monitor.log"

def setup_logging():
    """Configure logging to both file and terminal with clean formatting."""
    log_format = "%(asctime)s [%(levelname)s] %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    logging.basicConfig(
        level=logging.INFO,
        format=log_format,
        datefmt=date_format,
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
#  SEEN JOBS STORAGE (JSON persistence)
# ─────────────────────────────────────────────

SEEN_JOBS_FILE = "seen_jobs.json"

def load_seen_jobs() -> set:
    """Load previously seen job IDs from disk."""
    if not Path(SEEN_JOBS_FILE).exists():
        return set()
    try:
        with open(SEEN_JOBS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return set(data.get("seen_ids", []))
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning(f"Could not read seen jobs file: {e}. Starting fresh.")
        return set()

def save_seen_jobs(seen_ids: set):
    """Persist seen job IDs to disk."""
    with open(SEEN_JOBS_FILE, "w", encoding="utf-8") as f:
        json.dump({"seen_ids": list(seen_ids), "last_updated": datetime.now().isoformat()}, f, indent=2)

def make_job_id(job: dict) -> str:
    """
    Generate a stable unique ID for a job.
    Prefers URL-based ID; falls back to a hash of title+company.
    This prevents duplicate alerts even across restarts.
    """
    if job.get("url") and job["url"] != "N/A":
        # Extract numeric ID from URL if present, e.g. /job/12345
        match = re.search(r"/(\d+)", job["url"])
        if match:
            return f"id_{match.group(1)}"
        # Otherwise hash the URL
        return hashlib.sha256(job["url"].encode()).hexdigest()[:16]
    # Fallback: hash title + company
    fingerprint = f"{job.get('title', '')}{job.get('company', '')}".strip().lower()
    return hashlib.sha256(fingerprint.encode()).hexdigest()[:16]

# ─────────────────────────────────────────────
#  HTTP SESSION (requests)
# ─────────────────────────────────────────────

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
})

def fetch_page_with_requests(url: str, retries: int = 3, timeout: int = 20) -> str | None:
    """
    Fetch page HTML using requests with retry logic.
    Returns HTML string on success, None on failure.
    """
    for attempt in range(1, retries + 1):
        try:
            response = SESSION.get(url, timeout=timeout, allow_redirects=True)
            response.raise_for_status()
            logger.debug(f"[requests] Fetched {url} — HTTP {response.status_code}")
            return response.text
        except requests.exceptions.Timeout:
            logger.warning(f"[requests] Timeout on attempt {attempt}/{retries}")
        except requests.exceptions.HTTPError as e:
            logger.warning(f"[requests] HTTP error {e} on attempt {attempt}/{retries}")
        except requests.exceptions.RequestException as e:
            logger.warning(f"[requests] Request failed: {e} (attempt {attempt}/{retries})")

        if attempt < retries:
            wait = 5 * attempt
            logger.info(f"Retrying in {wait}s...")
            time.sleep(wait)

    return None

def fetch_page_with_selenium(url: str) -> str | None:
    """
    Fallback fetcher using Selenium (headless Chrome).
    Used when requests fails or page requires JavaScript rendering.
    """
    if not SELENIUM_AVAILABLE:
        logger.error("Selenium not installed. Run: pip install selenium webdriver-manager")
        return None

    logger.info("[selenium] Launching headless Chrome for JS-rendered content...")
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--window-size=1920,1080")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    driver = None
    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        })
        driver.get(url)
        # Wait up to 15s for at least one <article> or <div class*=job> to appear
        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "article, div[class*='job']"))
            )
        except Exception:
            logger.warning("[selenium] Wait timed out — parsing whatever loaded")

        time.sleep(2)  # Extra settle time for dynamic content
        html = driver.page_source
        logger.info("[selenium] Page fetched successfully via Chrome")
        return html
    except Exception as e:
        logger.error(f"[selenium] Error: {e}")
        return None
    finally:
        if driver:
            driver.quit()

def fetch_page(url: str) -> tuple[str | None, str]:
    """
    Smart fetcher: tries requests first, falls back to Selenium
    if the response looks like a JS-only page (no real job content).
    Returns (html, method_used).
    """
    html = fetch_page_with_requests(url)

    if html:
        soup = BeautifulSoup(html, "lxml")
        # Heuristic: if page has very little text or no links, it's likely JS-rendered
        text_len = len(soup.get_text(strip=True))
        links = len(soup.find_all("a"))
        if text_len < 200 or links < 3:
            logger.info("Page appears JS-rendered (minimal content). Switching to Selenium...")
            selenium_html = fetch_page_with_selenium(url)
            if selenium_html:
                return selenium_html, "selenium"
        return html, "requests"

    logger.info("requests failed. Attempting Selenium fallback...")
    selenium_html = fetch_page_with_selenium(url)
    return selenium_html, "selenium"

# ─────────────────────────────────────────────
#  PARSING — find jobs in HTML
# ─────────────────────────────────────────────

def find_element_text(soup_el, selectors: list) -> str:
    """Try each CSS selector in order, return first match's text."""
    for sel in selectors:
        found = soup_el.select_one(sel)
        if found:
            text = found.get_text(separator=" ", strip=True)
            if text:
                return text
    return "N/A"

def find_element_href(soup_el, selectors: list, base_url: str = "https://freelanceyard.com") -> str:
    """Try each selector, return first <a href> found (absolute URL)."""
    for sel in selectors:
        found = soup_el.select_one(sel)
        if found:
            href = found.get("href", "")
            if href:
                return urllib.parse.urljoin(base_url, href)
    return "N/A"

def find_job_cards(soup: BeautifulSoup) -> list:
    """
    Intelligently locate job card elements using multiple selector strategies.
    Returns list of BeautifulSoup Tag objects representing individual jobs.
    """
    for sel in SELECTORS["job_cards"]:
        cards = soup.select(sel)
        if len(cards) >= 1:
            logger.debug(f"Job cards found using selector: '{sel}' ({len(cards)} cards)")
            return cards

    # Last resort: find all <a> tags that link to job-like URLs
    logger.warning("No job card containers found. Trying link-based extraction...")
    job_links = soup.find_all("a", href=re.compile(r"/(job|project|task)/\d+", re.I))
    if job_links:
        logger.info(f"Found {len(job_links)} job links via URL pattern")
        return job_links  # Will parse as anchors directly

    return []

def parse_jobs(html: str) -> list[dict]:
    """
    Parse job listings from HTML.
    Returns list of job dicts with standardised keys.
    """
    soup = BeautifulSoup(html, "lxml")
    cards = find_job_cards(soup)

    if not cards:
        logger.warning("No job cards detected. Site structure may have changed.")
        return []

    jobs = []
    for card in cards:
        try:
            job = {
                "title":    find_element_text(card, SELECTORS["title"]),
                "company":  find_element_text(card, SELECTORS["company"]),
                "category": find_element_text(card, SELECTORS["category"]),
                "budget":   find_element_text(card, SELECTORS["budget"]),
                "date":     find_element_text(card, SELECTORS["date"]),
                "url":      find_element_href(card, SELECTORS["url"]),
            }
            # Only add if we got at least a title or URL
            if job["title"] != "N/A" or job["url"] != "N/A":
                jobs.append(job)
        except Exception as e:
            logger.debug(f"Skipping malformed card: {e}")
            continue

    logger.info(f"Parsed {len(jobs)} job listings from page")
    return jobs

# ─────────────────────────────────────────────
#  FILTERING
# ─────────────────────────────────────────────

def matches_filter(job: dict) -> bool:
    """
    Return True if job passes the category filter.
    If CATEGORY_FILTER is empty, all jobs pass.
    """
    if not CATEGORY_FILTER:
        return True

    searchable = " ".join([
        job.get("title", ""),
        job.get("category", ""),
    ]).lower()

    return any(keyword.lower() in searchable for keyword in CATEGORY_FILTER)

# ─────────────────────────────────────────────
#  EMAIL NOTIFICATIONS
# ─────────────────────────────────────────────

def build_email_body(jobs: list[dict]) -> tuple[str, str]:
    """Build both plain-text and HTML email bodies for multiple jobs."""

    # ── Plain text version ──
    lines = [
        "FreelanceYard Job Alert",
        "=" * 50,
        f"Found {len(jobs)} new job(s) — {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
    ]
    for i, job in enumerate(jobs, 1):
        lines += [
            f"Job #{i}",
            "-" * 30,
            f"Title    : {job['title']}",
            f"Company  : {job['company']}",
            f"Category : {job['category']}",
            f"Budget   : {job['budget']}",
            f"Posted   : {job['date']}",
            f"Link     : {job['url']}",
            "",
        ]
    lines.append("─" * 50)
    lines.append("You are receiving this alert from FreelanceYard Job Monitor.")
    plain = "\n".join(lines)

    # ── HTML version ──
    job_cards_html = ""
    for job in jobs:
        url_display = f'<a href="{job["url"]}" style="color:#2563eb;text-decoration:none;">View Job →</a>' \
                      if job["url"] != "N/A" else "N/A"
        job_cards_html += f"""
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:20px;margin-bottom:20px;">
          <h2 style="margin:0 0 12px;font-size:18px;color:#1e293b;">{job['title']}</h2>
          <table style="border-collapse:collapse;width:100%;font-size:14px;color:#475569;">
            <tr><td style="padding:5px 10px 5px 0;font-weight:600;color:#64748b;white-space:nowrap;">🏢 Company</td>
                <td style="padding:5px 0;">{job['company']}</td></tr>
            <tr><td style="padding:5px 10px 5px 0;font-weight:600;color:#64748b;white-space:nowrap;">🏷️ Category</td>
                <td style="padding:5px 0;">{job['category']}</td></tr>
            <tr><td style="padding:5px 10px 5px 0;font-weight:600;color:#64748b;white-space:nowrap;">💰 Budget</td>
                <td style="padding:5px 0;">{job['budget']}</td></tr>
            <tr><td style="padding:5px 10px 5px 0;font-weight:600;color:#64748b;white-space:nowrap;">📅 Posted</td>
                <td style="padding:5px 0;">{job['date']}</td></tr>
          </table>
          <div style="margin-top:14px;">{url_display}</div>
        </div>"""

    count_text = f"{len(jobs)} New Job{'s' if len(jobs) > 1 else ''} Found"
    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
    <body style="margin:0;padding:0;background:#f1f5f9;font-family:'Segoe UI',Arial,sans-serif;">
      <div style="max-width:600px;margin:30px auto;background:#ffffff;border-radius:14px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,0.08);">
        <!-- Header -->
        <div style="background:linear-gradient(135deg,#1d4ed8,#2563eb);padding:28px 32px;">
          <h1 style="margin:0;color:#fff;font-size:22px;font-weight:700;">🚀 FreelanceYard Job Alert</h1>
          <p style="margin:6px 0 0;color:#bfdbfe;font-size:14px;">{count_text} · {datetime.now().strftime('%B %d, %Y at %H:%M')}</p>
        </div>
        <!-- Body -->
        <div style="padding:28px 32px;">
          {job_cards_html}
          <p style="font-size:12px;color:#94a3b8;margin-top:24px;border-top:1px solid #e2e8f0;padding-top:16px;">
            Sent by <strong>FreelanceYard Job Monitor</strong> · Checking every {CHECK_INTERVAL_MINUTES} min ·
            <a href="{JOBS_URL}" style="color:#2563eb;">Browse all jobs</a>
          </p>
        </div>
      </div>
    </body>
    </html>"""

    return plain, html

def send_email(jobs: list[dict], retries: int = 3) -> bool:
    """
    Send email notification via Gmail SMTP (TLS on port 587).
    Returns True on success.
    """
    subject = f"New FreelanceYard Job Alert ({len(jobs)} job{'s' if len(jobs) > 1 else ''})"
    plain_body, html_body = build_email_body(jobs)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = EMAIL_ADDRESS
    msg["To"]      = RECEIVER_EMAIL
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    for attempt in range(1, retries + 1):
        try:
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
                server.sendmail(EMAIL_ADDRESS, RECEIVER_EMAIL, msg.as_string())
            logger.info(f"✅ Email sent successfully to {RECEIVER_EMAIL}")
            return True
        except smtplib.SMTPAuthenticationError:
            logger.error("❌ Gmail authentication failed. Check EMAIL_ADDRESS and EMAIL_PASSWORD (App Password).")
            return False  # No point retrying auth failures
        except smtplib.SMTPException as e:
            logger.warning(f"SMTP error on attempt {attempt}/{retries}: {e}")
        except Exception as e:
            logger.warning(f"Email send error on attempt {attempt}/{retries}: {e}")

        if attempt < retries:
            time.sleep(10 * attempt)

    logger.error("❌ Failed to send email after all retries.")
    return False

# ─────────────────────────────────────────────
#  TELEGRAM NOTIFICATIONS
# ─────────────────────────────────────────────

def send_telegram(jobs: list[dict]):
    """
    Send Telegram notification via Bot API.
    Sends one message per job for clean formatting in chats.
    """
    if not TELEGRAM_ENABLED:
        return

    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    for job in jobs:
        text = (
            f"🚀 *New Job on FreelanceYard*\n\n"
            f"*{job['title']}*\n"
            f"🏢 {job['company']}\n"
            f"🏷️ {job['category']}\n"
            f"💰 {job['budget']}\n"
            f"📅 {job['date']}\n"
            f"🔗 [View Job]({job['url']})"
        )
        payload = {
            "chat_id":    TELEGRAM_CHAT_ID,
            "text":       text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": False,
        }
        try:
            resp = requests.post(api_url, json=payload, timeout=15)
            resp.raise_for_status()
            logger.info(f"📱 Telegram notification sent for: {job['title']}")
        except Exception as e:
            logger.error(f"Telegram send failed: {e}")

# ─────────────────────────────────────────────
#  MAIN CHECK LOOP
# ─────────────────────────────────────────────

def check_for_new_jobs(seen_ids: set) -> tuple[list[dict], set]:
    """
    Fetch, parse, filter, and detect new jobs.
    Returns (new_jobs_list, updated_seen_ids).
    """
    logger.info("🔍 Checking for new jobs...")

    html, method = fetch_page(JOBS_URL)
    if not html:
        logger.error("Failed to fetch jobs page. Will retry next cycle.")
        return [], seen_ids

    logger.debug(f"Page fetched via {method}")
    jobs = parse_jobs(html)

    if not jobs:
        logger.warning("No jobs parsed — possible site structure change or empty page.")
        return [], seen_ids

    new_jobs = []
    for job in jobs:
        job_id = make_job_id(job)
        job["_id"] = job_id  # Attach ID for debugging

        if job_id in seen_ids:
            continue  # Already notified

        if not matches_filter(job):
            logger.debug(f"Filtered out: {job['title']}")
            seen_ids.add(job_id)  # Mark seen even if filtered
            continue

        logger.info(f"🆕 New job found: {job['title']} | {job['company']} | {job['budget']}")
        new_jobs.append(job)
        seen_ids.add(job_id)

    if not new_jobs:
        logger.info("✅ No new jobs found this cycle.")

    return new_jobs, seen_ids


def run():
    """Main entry point: runs the monitor loop indefinitely."""
    setup_logging()

    logger.info("=" * 60)
    logger.info("  FreelanceYard Job Monitor — Starting Up")
    logger.info(f"  Checking: {JOBS_URL}")
    logger.info(f"  Interval: every {CHECK_INTERVAL_MINUTES} minute(s)")
    logger.info(f"  Email to: {RECEIVER_EMAIL}")
    logger.info(f"  Telegram: {'Enabled' if TELEGRAM_ENABLED else 'Disabled'}")
    if CATEGORY_FILTER:
        logger.info(f"  Filter:   {', '.join(CATEGORY_FILTER)}")
    else:
        logger.info("  Filter:   None (all categories)")
    logger.info("=" * 60)

    seen_ids = load_seen_jobs()
    logger.info(f"Loaded {len(seen_ids)} previously seen job IDs from disk.")

    interval_seconds = CHECK_INTERVAL_MINUTES * 60

    while True:
        try:
            new_jobs, seen_ids = check_for_new_jobs(seen_ids)

            if new_jobs:
                # Save seen IDs immediately to prevent duplicate emails on crash/restart
                save_seen_jobs(seen_ids)

                # Send notifications
                send_email(new_jobs)
                send_telegram(new_jobs)

                logger.info(f"📬 Notified about {len(new_jobs)} new job(s).")
            else:
                save_seen_jobs(seen_ids)  # Keep file updated even with no new jobs

        except KeyboardInterrupt:
            logger.info("Monitor stopped by user. Goodbye!")
            sys.exit(0)
        except Exception as e:
            logger.error(f"Unexpected error in main loop: {e}")
            logger.debug(traceback.format_exc())

        next_check = datetime.now().strftime("%H:%M:%S")
        logger.info(f"⏳ Next check in {CHECK_INTERVAL_MINUTES} minute(s). (Current time: {next_check})")
        logger.info("-" * 60)
        time.sleep(interval_seconds)


if __name__ == "__main__":
    run()
