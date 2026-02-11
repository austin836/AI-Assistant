# Tesso Outreach Tool

Automated liquor store outreach system for **Tesso** (Premium Tequila Espresso Martini). Discovers liquor stores across New York State, scrapes their contact info, enriches leads via Apollo.io, and runs a full Gmail-based outreach campaign with automated follow-ups and meeting scheduling.

## What It Does

1. **Discovers** liquor stores across 20+ NY regions via Google search
2. **Scrapes** each store's website — bypasses age-gate prompts and extracts emails, phones, and addresses
3. **Enriches** leads through Apollo.io — finds decision-makers (owners, managers, buyers) and their direct contact info
4. **Sends outreach emails** via your Gmail account with personalized HTML templates
5. **Monitors replies** automatically — classifies responses as positive, negative, or neutral
6. **Follows up** every 3 days (configurable) for up to 4 rounds if no reply
7. **Schedules meetings** — detects when a store proposes a time and sends confirmation emails
8. **Tracks everything** in a local SQLite database with a rich CLI dashboard

## Setup

### 1. Prerequisites

- Python 3.11+
- A Google Cloud project with the Gmail API enabled
- An Apollo.io account with API access

### 2. Install Dependencies

```bash
cd AI-Assistant
pip install -r requirements.txt
```

### 3. Gmail API Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
2. Create a new project (or use an existing one)
3. Enable the **Gmail API**
4. Create an **OAuth 2.0 Client ID** (Application type: Desktop)
5. Download the credentials JSON file and save it as `credentials.json` in the project root
6. On first run, the tool will open a browser window for you to authorize access

### 4. Apollo.io Setup

1. Log in to [Apollo.io](https://app.apollo.io)
2. Go to **Settings > Integrations > API**
3. Copy your API key

### 5. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` with your actual values:

```
GMAIL_SENDER_EMAIL=you@gmail.com
APOLLO_API_KEY=your-key-here
SENDER_NAME=Your Name
SENDER_TITLE=CEO
```

## Usage

All commands are run via `python -m tesso <command>`.

### Step 1: Discover Stores

Search Google for liquor stores across NY and scrape their websites:

```bash
# Search all 20 NY regions
python -m tesso discover

# Search specific regions only
python -m tesso discover -r "Manhattan NY" -r "Brooklyn NY"

# Limit results per region
python -m tesso discover -n 10
```

### Step 2: Enrich with Apollo

Fill in missing contact info using Apollo.io:

```bash
# Enrich up to 50 stores
python -m tesso enrich

# Enrich a larger batch
python -m tesso enrich -l 100
```

### Step 3: Send Outreach

Send initial outreach emails:

```bash
# Send to up to 20 stores
python -m tesso outreach

# Preview without sending
python -m tesso outreach --dry-run

# Larger batch
python -m tesso outreach -l 50
```

### Step 4: Start the Scheduler

Run the background daemon that handles follow-ups and reply monitoring:

```bash
python -m tesso schedule
```

This will:
- Check Gmail for new replies every **30 minutes**
- Send follow-up emails every **6 hours** (to stores that are due)
- Classify replies automatically (positive / negative / neutral)
- Keep running until you press `Ctrl+C`

### Manual Commands

```bash
# Check for replies right now
python -m tesso check-replies

# Send pending follow-ups right now
python -m tesso follow-up

# View pipeline dashboard
python -m tesso status

# List all stores
python -m tesso list-stores

# Filter by status
python -m tesso list-stores -s replied

# Confirm a meeting (after a store agrees)
python -m tesso confirm 42 "2025-03-01 14:00" -n "Bring extra samples"
```

## Outreach Flow

```
PENDING
  |-- Initial email sent --> INITIAL_SENT
  |                            |-- No reply after 3 days --> FOLLOW_UP_1
  |                            |-- Reply (positive)     --> REPLIED
  |                            |-- Reply (negative)     --> DECLINED
  |
  FOLLOW_UP_1
  |-- No reply after 3 days --> FOLLOW_UP_2
  |-- Reply with time       --> MEETING_REQUESTED
  |
  FOLLOW_UP_2
  |-- No reply after 3 days --> FOLLOW_UP_3
  |
  FOLLOW_UP_3
  |-- No reply after 3 days --> FOLLOW_UP_4 (final, stops)
  |
  MEETING_REQUESTED
  |-- You confirm time      --> MEETING_CONFIRMED (confirmation email sent)
```

## Project Structure

```
tesso/
  __init__.py          # Package init
  __main__.py          # python -m tesso entry point
  cli.py               # Click CLI with all commands
  config.py            # Settings from .env via pydantic

  scraper/
    google_search.py   # Google search for liquor stores
    site_scraper.py    # Website scraping + age-gate bypass

  gmail/
    auth.py            # OAuth2 authentication
    client.py          # Send/receive/thread management

  apollo/
    client.py          # Apollo.io API (enrich orgs, find people)

  outreach/
    engine.py          # Template rendering + email dispatch

  scheduler/
    follow_up.py       # Follow-up logic + reply classification
    daemon.py          # APScheduler background daemon

  templates/
    initial_outreach.html
    follow_up_1.html
    follow_up_2.html
    follow_up_3.html
    meeting_confirm.html

  db/
    models.py          # SQLAlchemy models (Store, EmailLog)
```

## Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `GMAIL_CREDENTIALS_FILE` | `credentials.json` | Path to Google OAuth credentials |
| `GMAIL_TOKEN_FILE` | `token.json` | Path to cached auth token |
| `GMAIL_SENDER_EMAIL` | — | Your Gmail address |
| `APOLLO_API_KEY` | — | Apollo.io API key |
| `FOLLOW_UP_DAYS` | `3` | Days between follow-ups |
| `MAX_FOLLOW_UPS` | `4` | Max follow-up emails per store |
| `SENDER_NAME` | `CEO` | Your name in emails |
| `SENDER_TITLE` | `CEO` | Your title in emails |
| `COMPANY_NAME` | `Tesso` | Company name |
| `COMPANY_DESCRIPTION` | `Premium Tequila Espresso Martini` | Product description |
| `DATABASE_URL` | `sqlite:///tesso_outreach.db` | SQLAlchemy DB URL |
| `SCRAPE_DELAY_SECONDS` | `2` | Delay between scrape requests |
| `MAX_RESULTS_PER_SEARCH` | `20` | Google results per region |
