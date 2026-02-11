"""High-level Gmail client: send emails, read replies, manage threads."""

import base64
import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from tesso.config import settings
from tesso.gmail.auth import get_gmail_service


class GmailClient:
    """Wrapper around the Gmail API for Tesso outreach."""

    def __init__(self):
        self.service = get_gmail_service()
        self.sender = settings.gmail_sender_email

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------

    def send_email(
        self,
        to: str,
        subject: str,
        body_html: str,
        thread_id: str | None = None,
    ) -> dict:
        """Send an email (optionally within an existing thread).

        Returns {"message_id": ..., "thread_id": ...}.
        """
        msg = MIMEMultipart("alternative")
        msg["To"] = to
        msg["From"] = f"{settings.sender_name} <{self.sender}>"
        msg["Subject"] = subject

        msg.attach(MIMEText(body_html, "html"))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        body: dict = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id

        sent = (
            self.service.users()
            .messages()
            .send(userId="me", body=body)
            .execute()
        )

        return {
            "message_id": sent["id"],
            "thread_id": sent["threadId"],
        }

    def send_plain_email(
        self,
        to: str,
        subject: str,
        body_text: str,
        thread_id: str | None = None,
    ) -> dict:
        """Send a plain-text email."""
        msg = MIMEText(body_text, "plain")
        msg["To"] = to
        msg["From"] = f"{settings.sender_name} <{self.sender}>"
        msg["Subject"] = subject

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        body: dict = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id

        sent = (
            self.service.users()
            .messages()
            .send(userId="me", body=body)
            .execute()
        )
        return {
            "message_id": sent["id"],
            "thread_id": sent["threadId"],
        }

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    def get_thread(self, thread_id: str) -> dict:
        """Retrieve a full thread (all messages)."""
        return (
            self.service.users()
            .threads()
            .get(userId="me", id=thread_id, format="full")
            .execute()
        )

    def get_replies_to_thread(self, thread_id: str) -> list[dict]:
        """Return messages in a thread that were NOT sent by us (i.e. replies
        from the store)."""
        thread = self.get_thread(thread_id)
        replies: list[dict] = []

        for msg in thread.get("messages", []):
            headers = {
                h["name"].lower(): h["value"]
                for h in msg["payload"].get("headers", [])
            }
            from_addr = headers.get("from", "")
            if self.sender.lower() not in from_addr.lower():
                body = self._extract_body(msg)
                replies.append(
                    {
                        "message_id": msg["id"],
                        "from": from_addr,
                        "subject": headers.get("subject", ""),
                        "date": headers.get("date", ""),
                        "body": body,
                    }
                )

        return replies

    def check_for_new_replies(self, since_hours: int = 24) -> list[dict]:
        """Search inbox for recent replies (non-sent messages) in the last
        *since_hours* hours."""
        after = datetime.datetime.utcnow() - datetime.timedelta(hours=since_hours)
        after_ts = int(after.timestamp())
        query = f"is:inbox after:{after_ts} -from:me"

        results = (
            self.service.users()
            .messages()
            .list(userId="me", q=query, maxResults=50)
            .execute()
        )

        messages: list[dict] = []
        for item in results.get("messages", []):
            msg = (
                self.service.users()
                .messages()
                .get(userId="me", id=item["id"], format="full")
                .execute()
            )
            headers = {
                h["name"].lower(): h["value"]
                for h in msg["payload"].get("headers", [])
            }
            messages.append(
                {
                    "message_id": msg["id"],
                    "thread_id": msg["threadId"],
                    "from": headers.get("from", ""),
                    "subject": headers.get("subject", ""),
                    "date": headers.get("date", ""),
                    "body": self._extract_body(msg),
                }
            )

        return messages

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_body(msg: dict) -> str:
        """Extract the text body from a Gmail message payload."""
        payload = msg.get("payload", {})

        # Simple single-part message
        body_data = payload.get("body", {}).get("data")
        if body_data:
            return base64.urlsafe_b64decode(body_data).decode("utf-8", errors="replace")

        # Multipart — look for text/plain first, then text/html
        for part in payload.get("parts", []):
            mime = part.get("mimeType", "")
            data = part.get("body", {}).get("data")
            if data and mime == "text/plain":
                return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

        for part in payload.get("parts", []):
            mime = part.get("mimeType", "")
            data = part.get("body", {}).get("data")
            if data and mime == "text/html":
                return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

        return ""
