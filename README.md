# OutboxFlow — Bulk Email Scheduler & Slack Ops Platform

A full-stack web application built with **Python (Flask)**, **Google OAuth 2.0**, **APScheduler**, **SQLAlchemy**, **SMTP**, and **Slack Block Kit Webhooks / Bot API**. Designed for reliable, rate-limited bulk email scheduling with persistent job queues and real-time Slack notifications.

---

## Core Features

- **Google OAuth 2.0 Sign-In**: Secure OpenID Connect login via `Authlib` (stores Google profile & avatar, with an optional toggleable Demo Workspace mode for local testing).
- **Bulk Email Scheduling**:
  - Upload recipient lists via **CSV** (`email, name, company`) or paste directly.
  - Dynamic personalization tokens (`{{name}}`, `{{company}}`, `{{email}}`).
  - Staggered send scheduling (configurable **delay between emails** in seconds + **hourly rate limit**).
  - Persistent background worker (`APScheduler` polling SQLite/PostgreSQL) so scheduled jobs survive server restarts.
  - Campaign controls: **Pause**, **Resume**, **Cancel**, **Retry Failed**, and **Delete**.
- **Slack Integration**:
  - Supports both **Slack Incoming Webhooks** and **Slack Bot Token (`chat.postMessage`)**.
  - One-click **Test Connection** button right inside the dashboard.
  - Sends rich **Slack Block Kit** alerts on *Campaign Scheduled*, *Campaign Completed*, and *Delivery Failure*, with an auditable Slack delivery log.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| Backend | Python 3.11, Flask 3.0, Gunicorn |
| Auth | Google OAuth 2.0 (OpenID Connect) via `Authlib` |
| Database | SQLAlchemy (SQLite locally, PostgreSQL on Render/Railway) |
| Background Scheduler | `APScheduler` (DB-backed polling worker with hourly throttling) |
| Email Delivery | Python `smtplib` (Gmail App Password, Ethereal, Brevo, Resend SMTP, or Dry-Run fallback) |
| Slack Integration | Slack Incoming Webhooks & Slack Web API (`chat.postMessage`) with Block Kit |
| Frontend | HTML5, CSS3, Vanilla JavaScript (Fetch API, live polling) |
| Deployment | `render.yaml`, `Procfile`, `Dockerfile` |

---

## Local Setup (2 Minutes)

```bash
# 1. Create virtual environment & install dependencies
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Configure environment variables
cp .env.example .env
# Edit .env with your Google OAuth, SMTP, and Slack credentials

# 3. Run the app
python app.py
```

Open **http://localhost:5000** in your browser.

---

## Configuring Integrations

### 1. Google OAuth 2.0
1. Go to [Google Cloud Console → Credentials](https://console.cloud.google.com/apis/credentials).
2. Create an **OAuth 2.0 Client ID** (Application type: **Web application**).
3. Add **Authorized redirect URIs**:
   - Local: `http://localhost:5000/auth/google/callback`
   - Production: `https://<your-app>.onrender.com/auth/google/callback`
4. Copy `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` into `.env` (or Render Environment Variables).

### 2. SMTP Email Delivery
- **Gmail**: Enable 2-Step Verification → generate a **Google App Password** → set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER=you@gmail.com`, `SMTP_PASS=<16-char-app-password>`.
- **Safe Testing (Ethereal Email)**: Create a free inbox at [ethereal.email](https://ethereal.email) to test real SMTP without spamming real addresses.
- **Dry-Run Mode**: Leave `SMTP_USER` / `SMTP_PASS` blank to simulate deliveries while testing the scheduler & Slack alerts.

### 3. Slack Notifications
1. Go to [api.slack.com/apps](https://api.slack.com/apps) → **Create New App** → **From scratch**.
2. Enable **Incoming Webhooks** → **Add New Webhook to Workspace** → pick a channel.
3. Paste the `https://hooks.slack.com/services/...` URL in the **Slack Integration** tab inside OutboxFlow and click **Send Test Message**.

---

## Push to GitHub & Deploy Live (Render)

```bash
git init
git add .
git commit -m "Initial commit: OutboxFlow bulk email scheduler with Google OAuth & Slack"
git branch -M main
git remote add origin https://github.com/<your-username>/outboxflow-email-scheduler.git
git push -u origin main
```

### Deploy Free on Render
1. Go to [render.com](https://render.com) → **New +** → **Web Service** → connect your GitHub repo.
2. Render auto-detects `render.yaml` / `Procfile`:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --workers 1 --threads 4 --bind 0.0.0.0:$PORT`
3. Add your environment variables (`SECRET_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `ENABLE_DEMO_LOGIN=false`).
4. Click **Deploy** and add your live `https://<your-app>.onrender.com/auth/google/callback` URL to Google Cloud Console.

---

## 5-Minute Demo Video Script

1. **0:00 – 0:45 (Intro & Google Login)**: Show the live deployed URL, click **Continue with Google**, and land on the authenticated dashboard showing your Google profile & avatar.
2. **0:45 – 1:45 (Slack Integration)**: Open **Slack Integration**, paste/show your connected Slack Webhook, click **Send Test Message**, and show the live Block Kit message arriving in Slack.
3. **1:45 – 3:15 (Bulk Email Scheduling)**: Open **New Bulk Campaign**, upload `sample_recipients.csv`, show `{{name}}` and `{{company}}` personalization, set a 5-second delay and hourly limit, and submit. Show the **Campaign Scheduled** Slack alert firing immediately.
4. **3:15 – 4:15 (Live Queue & Delivery)**: Watch **Scheduled Queue** move to **Sent & Failed Logs** in real time, demonstrate **Pause/Resume**, and show the **Campaign Completed** summary arriving in Slack + received emails in your inbox.
5. **4:15 – 5:00 (Architecture Walkthrough)**: Briefly show the GitHub repository structure (`app.py`, `scheduler.py`, `services/`, `routes/`), explain DB-backed restart resilience and rate-limiting, and wrap up.
