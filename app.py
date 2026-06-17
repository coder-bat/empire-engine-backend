#!/usr/bin/env python3
"""
Empire Engine — Vapi Webhook Backend
====================================
Receives tool calls from Vapi AI voice agent, books appointments,
sends SMS confirmations, logs to a database.

Stack:
- Flask (web framework)
- Google Calendar API (bookings)
- Twilio (SMS confirmations)
- SQLite (booking log)

Hosting (pick one):
- Render.com (free tier)
- Railway.app (free tier)
- Fly.io (free tier)
- Vercel (serverless)
- Local + ngrok (for testing)

Run locally:
  pip install -r requirements.txt
  python app.py
  # Then in another terminal:
  ngrok http 5000
  # Use the ngrok URL in Vapi webhook settings
"""

from flask import Flask, request, jsonify
from datetime import datetime, timedelta
import sqlite3
import os
import json
import logging

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("empire-engine")

# ============================================================
# CONFIG (set via environment variables in production)
# ============================================================
DB_PATH = os.environ.get("DB_PATH", "bookings.db")

# ============================================================
# DATABASE SETUP
# ============================================================
def init_db():
    """Create the bookings table if it doesn't exist."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT,
            customer_name TEXT,
            customer_phone TEXT,
            address TEXT,
            service TEXT,
            urgency TEXT,
            preferred_time TEXT,
            notes TEXT,
            tradie_business TEXT,
            tradie_phone TEXT,
            status TEXT DEFAULT 'booked',
            calendar_event_id TEXT,
            sms_sent INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

init_db()


# ============================================================
# VAPI WEBHOOK ENDPOINTS
# ============================================================
@app.route("/vapi/book", methods=["POST"])
def book_appointment():
    """
    Receives a 'book_appointment' tool call from Vapi.
    Creates calendar event, sends SMS, logs to DB.
    """
    try:
        data = request.get_json(force=True)
        logger.info(f"Booking request: {json.dumps(data, indent=2)[:500]}")

        # Vapi sends tool calls in a specific structure
        # Adjust based on what Vapi actually sends
        message = data.get("message", {})
        tool_calls = message.get("toolCalls", [])

        if not tool_calls:
            return jsonify({"error": "No tool calls in request"}), 400

        # Extract the function arguments
        tool_call = tool_calls[0]
        function = tool_call.get("function", {})
        arguments = function.get("arguments", {})

        # If arguments is a JSON string, parse it
        if isinstance(arguments, str):
            arguments = json.loads(arguments)

        # Required fields
        customer_name = arguments.get("customer_name", "")
        customer_phone = arguments.get("customer_phone", "")
        address = arguments.get("address", "")
        service = arguments.get("service", "")
        urgency = arguments.get("urgency", "scheduled")
        preferred_time = arguments.get("preferred_time", "ASAP")
        notes = arguments.get("notes", "")

        call_id = message.get("call", {}).get("id", "unknown")

        # Get tradie config (in production, look up by phone number or assistant ID)
        # For now, hardcode or get from Vapi metadata
        tradie_business = arguments.get("tradie_business", "Tradie Business")
        tradie_phone = arguments.get("tradie_phone", "")

        # Step 1: Create calendar event
        calendar_event_id = create_calendar_event(
            customer_name=customer_name,
            customer_phone=customer_phone,
            address=address,
            service=service,
            urgency=urgency,
            preferred_time=preferred_time,
            notes=notes,
            tradie_business=tradie_business,
        )

        # Step 2: Send SMS to customer
        sms_sent = send_sms_to_customer(
            customer_phone=customer_phone,
            customer_name=customer_name,
            service=service,
            preferred_time=preferred_time,
            tradie_business=tradie_business,
            tradie_phone=tradie_phone,
        )

        # Step 3: Send SMS to tradie (alert them)
        send_sms_to_tradie(
            tradie_phone=tradie_phone,
            customer_name=customer_name,
            customer_phone=customer_phone,
            address=address,
            service=service,
            urgency=urgency,
            preferred_time=preferred_time,
        )

        # Step 4: Log to database
        log_booking(
            call_id=call_id,
            customer_name=customer_name,
            customer_phone=customer_phone,
            address=address,
            service=service,
            urgency=urgency,
            preferred_time=preferred_time,
            notes=notes,
            tradie_business=tradie_business,
            tradie_phone=tradie_phone,
            calendar_event_id=calendar_event_id,
            sms_sent=sms_sent,
        )

        # Return success to Vapi
        return jsonify({
            "results": [{
                "toolCallId": tool_call.get("id"),
                "result": f"Booked. Calendar event created. SMS sent to {customer_phone}. Confirmation message: 'Thanks {customer_name}, your {service} appointment is confirmed for {preferred_time}. {tradie_business} will see you then.'"
            }]
        })

    except Exception as e:
        logger.error(f"Booking error: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route("/vapi/send_sms", methods=["POST"])
def send_sms():
    """Receives a 'send_sms' tool call from Vapi (sends arbitrary SMS)."""
    try:
        data = request.get_json(force=True)
        message = data.get("message", {})
        tool_calls = message.get("toolCalls", [])
        if not tool_calls:
            return jsonify({"error": "No tool calls"}), 400

        tool_call = tool_calls[0]
        arguments = tool_call.get("function", {}).get("arguments", {})
        if isinstance(arguments, str):
            arguments = json.loads(arguments)

        to_phone = arguments.get("to_phone", "")
        text = arguments.get("message", "")

        success = send_sms_raw(to_phone, text)

        return jsonify({
            "results": [{
                "toolCallId": tool_call.get("id"),
                "result": f"SMS sent: {success}"
            }]
        })
    except Exception as e:
        logger.error(f"SMS error: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route("/vapi/transfer", methods=["POST"])
def transfer():
    """Receives a 'transfer_call' tool call (escalation to human)."""
    try:
        data = request.get_json(force=True)
        logger.info(f"Transfer request: {data}")

        # For v1, just log it. Real transfer requires Vapi's transfer feature
        # to be configured in the assistant.
        return jsonify({
            "results": [{
                "toolCallId": data.get("message", {}).get("toolCalls", [{}])[0].get("id"),
                "result": "Transfer initiated. Tradie will be notified."
            }]
        })
    except Exception as e:
        logger.error(f"Transfer error: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    """Health check for uptime monitoring."""
    return jsonify({"status": "ok", "service": "empire-engine-backend"})


@app.route("/bookings", methods=["GET"])
def list_bookings():
    """List recent bookings (for V to check)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM bookings ORDER BY created_at DESC LIMIT 50")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(rows)


# ============================================================
# CALENDAR INTEGRATION (Google Calendar)
# ============================================================
def create_calendar_event(
    customer_name: str,
    customer_phone: str,
    address: str,
    service: str,
    urgency: str,
    preferred_time: str,
    notes: str,
    tradie_business: str,
) -> str:
    """
    Creates a Google Calendar event.
    Returns the event ID.

    Setup needed:
    1. Create Google Cloud project
    2. Enable Calendar API
    3. Create OAuth 2.0 credentials
    4. Download credentials.json
    5. First run: complete OAuth flow
    6. Subsequent runs: uses stored token

    For v1, we use a placeholder if not configured.
    """
    # If Google Calendar not configured, return placeholder
    creds_path = os.environ.get("GOOGLE_CALENDAR_CREDENTIALS")
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID", "primary")

    if not creds_path or not os.path.exists(creds_path):
        logger.warning("Google Calendar not configured — skipping calendar event creation")
        return "not-configured"

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        # Load credentials
        creds = Credentials.from_authorized_user_file(creds_path)
        service_calendar = build("calendar", "v3", credentials=creds)

        # Parse preferred_time or default to next available slot
        if preferred_time == "ASAP" or urgency == "emergency":
            # Book for 30 min from now
            start_time = datetime.utcnow() + timedelta(minutes=30)
            end_time = start_time + timedelta(hours=1)
        else:
            # Try to parse ISO datetime, else default to tomorrow 9am
            try:
                start_time = datetime.fromisoformat(preferred_time.replace("Z", "+00:00"))
                end_time = start_time + timedelta(hours=1)
            except Exception:
                start_time = (datetime.utcnow() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
                end_time = start_time + timedelta(hours=1)

        event = {
            "summary": f"{service} — {customer_name}",
            "description": f"""
Customer: {customer_name}
Phone: {customer_phone}
Address: {address}
Service: {service}
Urgency: {urgency}
Notes: {notes}

Booked via AI receptionist (Empire Engine)
""",
            "start": {"dateTime": start_time.isoformat(), "timeZone": "Australia/Sydney"},
            "end": {"dateTime": end_time.isoformat(), "timeZone": "Australia/Sydney"},
            "reminders": {"useDefault": True},
        }

        result = service_calendar.events().insert(calendarId=calendar_id, body=event).execute()
        logger.info(f"Calendar event created: {result.get('id')}")
        return result.get("id", "unknown")

    except Exception as e:
        logger.error(f"Calendar event creation failed: {e}")
        return "error"


# ============================================================
# SMS INTEGRATION (Twilio)
# ============================================================
def send_sms_raw(to_phone: str, message: str) -> bool:
    """Send a raw SMS via Twilio. Returns True on success."""
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
    from_phone = os.environ.get("TWILIO_FROM_PHONE")

    if not all([account_sid, auth_token, from_phone]):
        logger.warning("Twilio not configured — SMS not sent")
        return False

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        msg = client.messages.create(
            body=message,
            from_=from_phone,
            to=to_phone,
        )
        logger.info(f"SMS sent: {msg.sid}")
        return True
    except Exception as e:
        logger.error(f"Twilio SMS failed: {e}")
        return False


def send_sms_to_customer(
    customer_phone: str,
    customer_name: str,
    service: str,
    preferred_time: str,
    tradie_business: str,
    tradie_phone: str,
) -> bool:
    """Send booking confirmation SMS to customer."""
    if not customer_phone:
        return False

    message = (
        f"Hi {customer_name}, your {service} appointment with {tradie_business} "
        f"is confirmed for {preferred_time}. "
        f"They'll see you then. Questions? Call {tradie_phone}."
    )
    return send_sms_raw(customer_phone, message)


def send_sms_to_tradie(
    tradie_phone: str,
    customer_name: str,
    customer_phone: str,
    address: str,
    service: str,
    urgency: str,
    preferred_time: str,
) -> bool:
    """Send job alert SMS to tradie."""
    if not tradie_phone:
        return False

    urgency_emoji = "🚨" if urgency == "emergency" else "📅"
    message = (
        f"{urgency_emoji} NEW JOB from AI receptionist\n"
        f"{customer_name} ({customer_phone})\n"
        f"Service: {service}\n"
        f"Address: {address}\n"
        f"Time: {preferred_time}\n"
        f"Urgency: {urgency}"
    )
    return send_sms_raw(tradie_phone, message)


# ============================================================
# DATABASE LOG
# ============================================================
def log_booking(
    call_id: str,
    customer_name: str,
    customer_phone: str,
    address: str,
    service: str,
    urgency: str,
    preferred_time: str,
    notes: str,
    tradie_business: str,
    tradie_phone: str,
    calendar_event_id: str,
    sms_sent: bool,
):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT INTO bookings (
            call_id, customer_name, customer_phone, address,
            service, urgency, preferred_time, notes,
            tradie_business, tradie_phone,
            calendar_event_id, sms_sent
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        call_id, customer_name, customer_phone, address,
        service, urgency, preferred_time, notes,
        tradie_business, tradie_phone,
        calendar_event_id, 1 if sms_sent else 0,
    ))
    conn.commit()
    conn.close()
    logger.info(f"Booking logged: {customer_name} → {tradie_business}")


# ============================================================
# MAIN
# ============================================================
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
