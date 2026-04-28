# FreelanceYard Job Monitor 🚀

Automatically monitors [freelanceyard.com/en/jobs](https://freelanceyard.com/en/jobs) and sends
**email + Telegram** notifications whenever a new job is posted — no duplicates, no missed listings.

---

## Features

- ✅ Requests + BeautifulSoup (fast, lightweight)
- ✅ Auto-fallback to Selenium if page uses JavaScript rendering
- ✅ Checks every 15 minutes (configurable)
- ✅ Persistent seen-jobs store (JSON) — survives restarts
- ✅ Unique job ID via URL or content hash — zero duplicates
- ✅ Gmail SMTP email with professional HTML template
- ✅ Optional Telegram bot notification
- ✅ Category/keyword filter (Python, AI, SQL, etc.)
- ✅ Full retry logic, timeout handling, and file logging
- ✅ Easy to run 24/7 on Windows (Task Scheduler) or Linux (systemd)

---

## File Structure

```
freelanceyard-monitor/
├── monitor.py                    ← Main script
├── requirements.txt              ← Python dependencies
├── seen_jobs.json                ← Auto-created; tracks seen jobs
├── freelanceyard_monitor.log     ← Auto-created; rolling log file
├── freelanceyard_task.xml        ← Windows Task Scheduler config
└── freelanceyard-monitor.service ← Linux systemd config
```

---

## Step 1 — Prerequisites

- Python 3.10 or newer
- pip package manager
- A Gmail account with an App Password

Check your Python version:
```bash
python3 --version
```

---

## Step 2 — Install Dependencies

```bash
pip install -r requirements.txt
```

This installs:
- `requests` — HTTP client
- `beautifulsoup4` + `lxml` — HTML parser
- `selenium` + `webdriver-manager` — JS fallback (auto-downloads ChromeDriver)

---

## Step 3 — Create a Gmail App Password

> Regular Gmail passwords won't work. You need an **App Password**.

1. Go to your Google Account: https://myaccount.google.com/security
2. Enable **2-Step Verification** if not already on
3. Go to: https://myaccount.google.com/apppasswords
4. Under "Select app" choose **Mail**
5. Under "Select device" choose **Other (custom name)** → type `FreelanceYardMonitor`
6. Click **Generate**
7. Copy the 16-character password (e.g. `abcd efgh ijkl mnop`)

---

## Step 4 — Configure the Script

Open `monitor.py` and edit the **CONFIGURATION** block at the top:

```python
EMAIL_ADDRESS      = "you@gmail.com"         # Your Gmail
EMAIL_PASSWORD     = "abcd efgh ijkl mnop"   # Your App Password (spaces OK)
RECEIVER_EMAIL     = "you@gmail.com"         # Where to receive alerts

TELEGRAM_ENABLED   = False                   # Set True to enable Telegram
TELEGRAM_BOT_TOKEN = "..."                   # See below for setup
TELEGRAM_CHAT_ID   = "..."                   # Your Telegram user/chat ID

CHECK_INTERVAL_MINUTES = 15                  # Check frequency

# Optional: filter by keyword. Empty = all jobs.
CATEGORY_FILTER = ["python", "data analysis", "sql", "power bi", "ai"]
```

### Optional — Telegram Setup

1. Open Telegram and search for **@BotFather**
2. Send `/newbot`, follow the prompts, copy the bot token
3. Start a chat with your new bot
4. Visit: `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
5. Send any message to the bot, then refresh that URL
6. Find `"chat":{"id":XXXXXXXX}` — that's your Chat ID

---

## Step 5 — Run the Script

```bash
python3 monitor.py
```

You should see output like:
```
2024-05-15 10:00:00 [INFO] ============================================================
2024-05-15 10:00:00 [INFO]   FreelanceYard Job Monitor — Starting Up
2024-05-15 10:00:00 [INFO]   Checking: https://freelanceyard.com/en/jobs
2024-05-15 10:00:00 [INFO]   Interval: every 15 minute(s)
2024-05-15 10:00:00 [INFO] ============================================================
2024-05-15 10:00:00 [INFO] Loaded 0 previously seen job IDs from disk.
2024-05-15 10:00:00 [INFO] 🔍 Checking for new jobs...
2024-05-15 10:00:02 [INFO] Parsed 24 job listings from page
2024-05-15 10:00:02 [INFO] 🆕 New job found: Python Developer | Acme Corp | $500-$1000
2024-05-15 10:00:02 [INFO] ✅ Email sent successfully to you@gmail.com
2024-05-15 10:00:02 [INFO] ⏳ Next check in 15 minute(s).
```

---

## Step 6 — Run 24/7 on Windows (Task Scheduler)

### Method A — Using the provided XML

1. Edit `freelanceyard_task.xml` and update the path to your script
2. Open **Task Scheduler** → Action → Import Task → select the XML file
3. Done — runs on every boot

### Method B — Manual setup

1. Open **Task Scheduler** → Create Basic Task
2. Name: `FreelanceYard Monitor`
3. Trigger: **When computer starts**
4. Action: **Start a program**
   - Program: `python`
   - Arguments: `C:\path\to\monitor.py`
   - Start in: `C:\path\to\freelanceyard-monitor\`
5. Check: **Run whether user is logged on or not**

### Keep it running in a hidden window

Create `run_monitor.vbs`:
```vbscript
Set WshShell = CreateObject("WScript.Shell")
WshShell.Run "cmd /c python C:\path\to\monitor.py >> C:\path\to\monitor_stdout.log 2>&1", 0, False
```
Use this `.vbs` file as the startup target instead.

---

## Step 7 — Run 24/7 on Linux VPS (systemd)

### Setup

```bash
# 1. Copy files to server
scp -r freelanceyard-monitor/ user@your-vps:/home/ubuntu/

# 2. SSH into VPS and install dependencies
ssh user@your-vps
cd /home/ubuntu/freelanceyard-monitor
pip3 install -r requirements.txt

# 3. Edit the service file with correct paths
nano freelanceyard-monitor.service

# 4. Copy service file and enable
sudo cp freelanceyard-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable freelanceyard-monitor
sudo systemctl start freelanceyard-monitor
```

### Useful commands

```bash
# Check status
sudo systemctl status freelanceyard-monitor

# View live logs
sudo journalctl -u freelanceyard-monitor -f

# Stop / restart
sudo systemctl stop freelanceyard-monitor
sudo systemctl restart freelanceyard-monitor
```

### Using screen (simpler alternative)

```bash
screen -S freelanceyard
python3 monitor.py
# Press Ctrl+A then D to detach
# Reconnect later with: screen -r freelanceyard
```

---

## Troubleshooting

| Problem | Solution |
|---|---|
| `SMTPAuthenticationError` | Re-check Gmail App Password; ensure 2FA is on |
| `No jobs parsed` | Site layout may have changed — update `SELECTORS` in `monitor.py` |
| `Selenium not found` | Run `pip install selenium webdriver-manager` |
| `403 Forbidden` | Script will auto-switch to Selenium with different UA |
| Duplicate emails | Check `seen_jobs.json` is writable; don't delete it while running |
| Email going to spam | Add sender to contacts; use same send/receive address |

---

## Updating Selectors

If the FreelanceYard website redesigns, update the `SELECTORS` dict in `monitor.py`:

```python
SELECTORS = {
    "job_cards": ["article.job", "div.job-card"],   # Container for each job
    "title":     ["h2 a", ".job-title a"],           # Job title link
    "company":   [".company", ".client"],            # Company name
    "category":  [".category", ".tag"],              # Job category/tags
    "budget":    [".budget", ".price"],              # Budget/salary
    "date":      ["time", ".date"],                  # Posted date
    "url":       ["h2 a", ".job-title a"],           # Job URL
}
```

Use your browser's DevTools (F12 → Inspector) to find the correct CSS selectors.

---

## License

MIT — Free to use, modify, and distribute.
