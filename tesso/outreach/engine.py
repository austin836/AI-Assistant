"""Outreach engine — renders email templates and sends them via Gmail,
tracking everything in the database."""

import datetime
import os

from jinja2 import Environment, FileSystemLoader

from tesso.config import settings
from tesso.gmail.client import GmailClient
from tesso.db.models import Store, EmailLog, OutreachStatus, get_session

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "..", "templates")

_jinja_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=False,
)


def _template_context(store: Store) -> dict:
    """Build the Jinja2 context dict for a store."""
    return {
        "store_name": store.name,
        "store_address": store.address or "",
        "contact_name": store.contact_name or "",
        "sender_name": settings.sender_name,
        "sender_title": settings.sender_title,
        "sender_email": settings.gmail_sender_email,
        "company_name": settings.company_name,
        "company_description": settings.company_description,
        "meeting_time": (
            store.meeting_time.strftime("%A, %B %d at %I:%M %p")
            if store.meeting_time
            else "TBD"
        ),
    }


# Map outreach status → template file
_TEMPLATE_MAP: dict[str, str] = {
    OutreachStatus.PENDING.value: "initial_outreach.html",
    OutreachStatus.INITIAL_SENT.value: "follow_up_1.html",
    OutreachStatus.FOLLOW_UP_1.value: "follow_up_2.html",
    OutreachStatus.FOLLOW_UP_2.value: "follow_up_3.html",
    OutreachStatus.FOLLOW_UP_3.value: "follow_up_3.html",  # reuse last template
}

# Status progression
_NEXT_STATUS: dict[str, str] = {
    OutreachStatus.PENDING.value: OutreachStatus.INITIAL_SENT.value,
    OutreachStatus.INITIAL_SENT.value: OutreachStatus.FOLLOW_UP_1.value,
    OutreachStatus.FOLLOW_UP_1.value: OutreachStatus.FOLLOW_UP_2.value,
    OutreachStatus.FOLLOW_UP_2.value: OutreachStatus.FOLLOW_UP_3.value,
    OutreachStatus.FOLLOW_UP_3.value: OutreachStatus.FOLLOW_UP_4.value,
}


def send_outreach_email(store: Store, gmail: GmailClient | None = None) -> bool:
    """Send the next appropriate outreach email to a store.

    Returns True if an email was sent, False if the store is ineligible.
    """
    if not store.email:
        print(f"  [!] No email for {store.name} — skipping.")
        return False

    # Don't email stores that have replied, confirmed, declined, etc.
    terminal_statuses = {
        OutreachStatus.REPLIED.value,
        OutreachStatus.MEETING_REQUESTED.value,
        OutreachStatus.MEETING_CONFIRMED.value,
        OutreachStatus.DECLINED.value,
        OutreachStatus.UNSUBSCRIBED.value,
        OutreachStatus.FOLLOW_UP_4.value,
    }
    if store.status in terminal_statuses:
        return False

    template_name = _TEMPLATE_MAP.get(store.status)
    if not template_name:
        return False

    if gmail is None:
        gmail = GmailClient()

    # Render email body
    tmpl = _jinja_env.get_template(template_name)
    ctx = _template_context(store)
    body_html = tmpl.render(**ctx)

    # Build subject line
    if store.status == OutreachStatus.PENDING.value:
        subject = f"{settings.company_name} x {store.name} — Premium {settings.company_description} Sample"
    else:
        subject = f"Re: {settings.company_name} x {store.name} — Premium {settings.company_description} Sample"

    # Find existing thread ID for follow-ups
    db = get_session()
    thread_id = None
    if store.status != OutreachStatus.PENDING.value:
        last_email = (
            db.query(EmailLog)
            .filter_by(store_id=store.id, direction="sent")
            .order_by(EmailLog.sent_at.desc())
            .first()
        )
        if last_email:
            thread_id = last_email.gmail_thread_id

    # Send
    result = gmail.send_email(
        to=store.email,
        subject=subject,
        body_html=body_html,
        thread_id=thread_id,
    )

    # Log the email
    log = EmailLog(
        store_id=store.id,
        gmail_message_id=result["message_id"],
        gmail_thread_id=result["thread_id"],
        direction="sent",
        subject=subject,
        body=body_html,
    )
    db.add(log)

    # Update store status
    store.status = _NEXT_STATUS.get(store.status, store.status)
    store.follow_up_count += 1
    store.last_contacted_at = datetime.datetime.utcnow()
    store.next_follow_up_at = datetime.datetime.utcnow() + datetime.timedelta(
        days=settings.follow_up_days
    )

    db.add(store)
    db.commit()
    db.close()

    print(f"  [✓] Sent to {store.email} ({store.name}) — status → {store.status}")
    return True


def send_meeting_confirmation(store: Store, gmail: GmailClient | None = None) -> bool:
    """Send a meeting confirmation email after a time is agreed upon."""
    if not store.email or not store.meeting_time:
        return False

    if gmail is None:
        gmail = GmailClient()

    tmpl = _jinja_env.get_template("meeting_confirm.html")
    ctx = _template_context(store)
    body_html = tmpl.render(**ctx)

    subject = f"Confirmed: {settings.company_name} tasting at {store.name} — {store.meeting_time.strftime('%b %d')}"

    # Thread back into existing conversation
    db = get_session()
    thread_id = None
    last_email = (
        db.query(EmailLog)
        .filter_by(store_id=store.id)
        .order_by(EmailLog.sent_at.desc())
        .first()
    )
    if last_email:
        thread_id = last_email.gmail_thread_id

    result = gmail.send_email(
        to=store.email,
        subject=subject,
        body_html=body_html,
        thread_id=thread_id,
    )

    log = EmailLog(
        store_id=store.id,
        gmail_message_id=result["message_id"],
        gmail_thread_id=result["thread_id"],
        direction="sent",
        subject=subject,
        body=body_html,
    )
    db.add(log)

    store.status = OutreachStatus.MEETING_CONFIRMED.value
    db.add(store)
    db.commit()
    db.close()

    print(f"  [✓] Meeting confirmation sent to {store.email} ({store.name})")
    return True
