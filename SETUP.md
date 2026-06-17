# Empire Engine Backend — Setup Guide

## What This Is

A Flask webhook backend that handles tool calls from the Vapi AI voice agent.
When the AI says "I'll book that for you", this backend:

1. Receives the booking details from Vapi
2. Creates a Google Calendar event
3. Sends SMS confirmation to the customer
4. Sends SMS alert to the tradie
5. Logs the booking to a SQLite database

## Quick Start (local dev)

```bash
# Install dependencies
cd ~/empire-engine/fulfillment/backend
pip install -r requirements.txt

# Run locally
python app.py
# Server runs on http://localhost:5000

# Expose to internet (for Vapi to call)
# Install ngrok: brew install ngrok
ngrok http 5000
# Copy the https URL (e.g. https://abc123.ngrok-free.app)
# Use this as your Vapi webhook server URL
```

## Environment Variables (set before production)

```bash
export DB_PATH="bookings.db"                    # SQLite database
export GOOGLE_CALENDAR_CREDENTIALS="creds.json" # Google OAuth credentials
export GOOGLE_CALENDAR_ID="primary"             # Calendar to book into
export TWILIO_ACCOUNT_SID="AC..."               # Twilio account SID
export TWILIO_AUTH_TOKEN="..."                  # Twilio auth token
export TWILIO_FROM_PHONE="+61..."               # Twilio AU phone number
export PORT="5000"                              # Server port
export FLASK_DEBUG="0"                          # 1 for debug, 0 for prod
```

## Production Hosting (recommended)

### Option 1: Render.com (easiest, free tier)

1. Push `~/empire-engine/fulfillment/backend/` to a GitHub repo
2. Sign up at https://render.com
3. New Web Service → connect repo
4. Build command: `pip install -r requirements.txt`
5. Start command: `gunicorn -w 2 -b 0.0.0.0:$PORT app:app`
6. Add env vars in dashboard
7. Get your service URL (e.g. `https://empire-engine.onrender.com`)
8. Use that as the Vapi webhook URL

### Option 2: Railway.app (similar to Render)

1. Sign up at https://railway.app
2. New Project → Deploy from GitHub
3. Add a `Procfile`: `web: gunicorn -w 2 -b 0.0.0.0:$PORT app:app`
4. Set env vars
5. Get the URL

### Option 3: Fly.io (slightly more involved, edge deployment)

1. Install flyctl: `brew install flyctl`
2. `fly launch` in the backend dir
3. `fly secrets set TWILIO_ACCOUNT_SID=...`
4. `fly deploy`

## Google Calendar Setup (one-time)

1. Go to https://console.cloud.google.com
2. Create a new project
3. Enable Google Calendar API
4. Create OAuth 2.0 credentials (Desktop app)
5. Download `credentials.json` to the backend dir
6. First run: complete OAuth flow in browser
7. Subsequent runs: uses stored `token.json`

For production: use a service account instead of OAuth.

## Twilio Setup (one-time)

1. Sign up at https://twilio.com
2. Verify your AU phone number (or buy a new one, ~A$2/mo)
3. Get Account SID + Auth Token from console
4. Set env vars

## Vapi Setup (one-time)

1. Sign in to Vapi dashboard
2. Edit your assistant
3. Add Tool → Function
4. Function name: `book_appointment`
5. Server URL: `https://your-backend-url.com/vapi/book`
6. Add the JSON schema from VAPI-SETUP.md
7. Repeat for `send_sms` and `transfer_call` tools

## Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/vapi/book` | POST | Receives booking tool calls from Vapi |
| `/vapi/send_sms` | POST | Sends arbitrary SMS via Twilio |
| `/vapi/transfer` | POST | Handles call transfers |
| `/health` | GET | Health check |
| `/bookings` | GET | List recent bookings (for V to monitor) |

## Testing

After setup, in Vapi dashboard click "Test Call" and try:
- "I have a burst pipe, I need a plumber"
- "Can you book me in for next Tuesday morning?"

Verify:
1. The AI collects name, phone, address correctly
2. The /vapi/book endpoint is called
3. SMS goes to the tradie (alert)
4. SMS goes to the customer (confirmation)
5. Calendar event is created (if Google Calendar configured)
6. Booking appears in the database

## Cost Estimate (per client)

| Service | Cost/month |
|---|---|
| Render.com (free tier) | A$0 |
| Twilio AU number | A$2-3 |
| Twilio SMS (~200/customer) | A$5-15 |
| Google Calendar API | A$0 (free tier is 1M queries/day) |
| **Total per client** | **A$7-18/mo** |

Plus Vapi minutes (~A$50-80/mo) and ElevenLabs voice (free).
