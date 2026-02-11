"""Automated follow-up scheduler and reply monitor.

This module provides two main jobs:
1. **Follow-up job** — checks every store that is due for a follow-up and
   sends the next email in the sequence.
2. **Reply monitor job** — polls Gmail for new incoming replies, matches
   them to stores, and updates status accordingly.
"""

import datetime
import re

from tesso.config import settings
from tesso.db.models import (
    Store,
    EmailLog,
    OutreachStatus,
    get_session,
)
from tesso.gmail.client import GmailClient
from tesso.outreach.engine import send_outreach_email, send_meeting_confirmation


# ------------------------------------------------------------------
# Reply analysis — simple keyword-based intent detection
# ------------------------------------------------------------------

_POSITIVE_PATTERNS = [
    r"\byes\b",
    r"\bsure\b",
    r"\bsounds good\b",
    r"\binterested\b",
    r"\blet'?s (do|set|schedule)\b",
    r"\bcome (by|in|over)\b",
    r"\bstop by\b",
    r"\bwork(s)? for (me|us)\b",
    r"\bavailable\b",
    r"\bwould love\b",
    r"\bsample\b",
    r"\btasting\b",
]

_NEGATIVE_PATTERNS = [
    r"\bnot interested\b",
    r"\bno thanks\b",
    r"\bno thank you\b",
    r"\bpass\b",
    r"\bremove me\b",
    r"\bunsubscribe\b",
    r"\bstop (emailing|contacting)\b",
    r"\bdon'?t (contact|email)\b",
]

_TIME_PATTERNS = [
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b",
    r"\b(morning|afternoon|evening)\b",
    r"\b(next week|this week|tomorrow)\b",
    r"\b\d{1,2}/\d{1,2}\b",
]


def classify_reply(body: str) -> str:
    """Classify an incoming reply as one of:
    - 'positive_with_time' — they agreed and suggested a time
    - 'positive' — they're interested but no specific time
    - 'negative' — they declined or asked to stop
    - 'neutral' — unclear / needs manual review
    """
    text = body.lower()

    is_negative = any(re.search(p, text) for p in _NEGATIVE_PATTERNS)
    if is_negative:
        return "negative"

    is_positive = any(re.search(p, text) for p in _POSITIVE_PATTERNS)
    has_time = any(re.search(p, text) for p in _TIME_PATTERNS)

    if is_positive and has_time:
        return "positive_with_time"
    if is_positive:
        return "positive"

    return "neutral"


def _extract_proposed_time(body: str) -> str | None:
    """Try to pull out the proposed meeting time from a reply body.
    Returns raw text of the time reference for manual confirmation.
    """
    text = body.lower()
    matches = []
    for pattern in _TIME_PATTERNS:
        found = re.findall(pattern, text)
        for m in found:
            if isinstance(m, tuple):
                matches.append(" ".join(m).strip())
            else:
                matches.append(m.strip())
    return ", ".join(matches) if matches else None


# ------------------------------------------------------------------
# Follow-up job
# ------------------------------------------------------------------

def run_follow_ups() -> int:
    """Check all stores that are due for a follow-up and send the next
    email.  Returns the number of emails sent.
    """
    db = get_session()
    now = datetime.datetime.utcnow()

    due_stores = (
        db.query(Store)
        .filter(
            Store.next_follow_up_at <= now,
            Store.status.notin_([
                OutreachStatus.REPLIED.value,
                OutreachStatus.MEETING_REQUESTED.value,
                OutreachStatus.MEETING_CONFIRMED.value,
                OutreachStatus.DECLINED.value,
                OutreachStatus.UNSUBSCRIBED.value,
                OutreachStatus.FOLLOW_UP_4.value,
            ]),
            Store.follow_up_count < settings.max_follow_ups,
            Store.email.isnot(None),
            Store.email != "",
        )
        .all()
    )

    gmail = GmailClient()
    sent_count = 0

    print(f"\n[Follow-Up] {len(due_stores)} store(s) due for follow-up.")
    for store in due_stores:
        if send_outreach_email(store, gmail):
            sent_count += 1

    db.close()
    print(f"[Follow-Up] Sent {sent_count} follow-up email(s).\n")
    return sent_count


# ------------------------------------------------------------------
# Reply monitor job
# ------------------------------------------------------------------

def check_replies() -> dict:
    """Poll Gmail for new replies, match them to stores, and update
    statuses.

    Returns a summary dict: {processed: int, positive: int, negative: int,
    meetings: int, neutral: int}.
    """
    gmail = GmailClient()
    db = get_session()

    # Check replies in the last 24h (overlap is fine — we deduplicate)
    new_messages = gmail.check_for_new_replies(since_hours=24)
    print(f"\n[Reply Monitor] Found {len(new_messages)} new message(s) to process.")

    stats = {"processed": 0, "positive": 0, "negative": 0, "meetings": 0, "neutral": 0}

    for msg in new_messages:
        thread_id = msg["thread_id"]

        # Check if we already logged this message
        existing = (
            db.query(EmailLog)
            .filter_by(gmail_message_id=msg["message_id"])
            .first()
        )
        if existing:
            continue

        # Find the store by matching thread_id to our sent emails
        sent_log = (
            db.query(EmailLog)
            .filter_by(gmail_thread_id=thread_id, direction="sent")
            .first()
        )
        if not sent_log:
            continue  # Not a reply to our outreach

        store = db.query(Store).filter_by(id=sent_log.store_id).first()
        if not store:
            continue

        # Log the incoming reply
        reply_log = EmailLog(
            store_id=store.id,
            gmail_message_id=msg["message_id"],
            gmail_thread_id=thread_id,
            direction="received",
            subject=msg.get("subject", ""),
            body=msg.get("body", ""),
        )
        db.add(reply_log)

        # Classify the reply
        intent = classify_reply(msg.get("body", ""))
        stats["processed"] += 1

        if intent == "negative":
            store.status = OutreachStatus.DECLINED.value
            store.next_follow_up_at = None
            stats["negative"] += 1
            print(f"  [{store.name}] Declined / unsubscribed.")

        elif intent in ("positive", "positive_with_time"):
            store.status = OutreachStatus.REPLIED.value
            store.next_follow_up_at = None
            stats["positive"] += 1

            if intent == "positive_with_time":
                proposed = _extract_proposed_time(msg.get("body", ""))
                store.status = OutreachStatus.MEETING_REQUESTED.value
                store.meeting_notes = f"Proposed time from reply: {proposed}"
                stats["meetings"] += 1
                print(f"  [{store.name}] Positive reply with proposed time: {proposed}")
            else:
                print(f"  [{store.name}] Positive reply — needs time scheduling.")

        else:
            stats["neutral"] += 1
            print(f"  [{store.name}] Neutral reply — flagged for manual review.")

        db.add(store)

    db.commit()
    db.close()

    print(f"[Reply Monitor] Summary: {stats}\n")
    return stats
