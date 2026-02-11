"""Gmail OAuth2 authentication flow.

Prerequisites
-------------
1. Go to https://console.cloud.google.com/apis/credentials
2. Create an OAuth 2.0 Client ID (Desktop application).
3. Download the JSON and save it as ``credentials.json`` in the project root
   (or wherever GMAIL_CREDENTIALS_FILE points).
4. Enable the **Gmail API** in your Google Cloud project.
"""

import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from tesso.config import settings

# Full Gmail access so we can send, read, and manage threads.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
]


def get_gmail_service():
    """Authenticate and return a Gmail API service object.

    On first run this will open a browser for OAuth consent.  After that
    the refresh token is cached in ``token.json``.
    """
    creds = None

    if os.path.exists(settings.gmail_token_file):
        creds = Credentials.from_authorized_user_file(
            settings.gmail_token_file, SCOPES
        )

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                settings.gmail_credentials_file, SCOPES
            )
            creds = flow.run_local_server(port=0)

        with open(settings.gmail_token_file, "w") as f:
            f.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)
