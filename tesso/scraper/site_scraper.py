"""Visit a liquor store website, bypass age-gate prompts, and extract
contact information (email, phone, address, contact name)."""

import re
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
import phonenumbers

from tesso.config import settings

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
}

# Common age-gate cookie / param values that bypass the "Are you 21?" wall.
AGE_GATE_COOKIES = {
    "age_verified": "true",
    "ageVerified": "true",
    "is_age_verified": "1",
    "age-verified": "true",
    "av": "true",
    "over21": "true",
    "agegate": "passed",
    "age_check": "verified",
    "AgeGateResponse": "true",
    "ageGate": "true",
    "isOfAge": "true",
    "birth_date": "1990-01-01",
}

EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)
PHONE_RE = re.compile(
    r"(\+?1?[\s\-.]?\(?\d{3}\)?[\s\-.]?\d{3}[\s\-.]?\d{4})"
)

# Pages most likely to contain contact info
CONTACT_PATHS = [
    "/contact",
    "/contact-us",
    "/contactus",
    "/about",
    "/about-us",
    "/aboutus",
    "/info",
    "/store-info",
    "/location",
    "/locations",
]


def _get_page(url: str, session: requests.Session) -> BeautifulSoup | None:
    """Fetch a page with age-gate cookies pre-set."""
    try:
        resp = session.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "lxml")
    except Exception:
        return None


def _bypass_age_gate(session: requests.Session, base_url: str) -> None:
    """Pre-load cookies that most Shopify / WooCommerce / custom age-gate
    implementations check so the next request sees gated content."""
    domain = urlparse(base_url).netloc
    for name, value in AGE_GATE_COOKIES.items():
        session.cookies.set(name, value, domain=domain)


def _extract_emails(soup: BeautifulSoup, text: str) -> list[str]:
    """Pull emails from page HTML."""
    emails: set[str] = set()

    # mailto: links
    for a in soup.select("a[href^='mailto:']"):
        raw = a["href"].replace("mailto:", "").split("?")[0].strip()
        if EMAIL_RE.match(raw):
            emails.add(raw.lower())

    # Regex over visible text
    for match in EMAIL_RE.findall(text):
        cleaned = match.lower().strip()
        # filter out common false-positives (image filenames, etc.)
        if not cleaned.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")):
            emails.add(cleaned)

    return list(emails)


def _extract_phones(text: str) -> list[str]:
    """Pull US phone numbers from page text and validate them."""
    phones: set[str] = set()
    for raw in PHONE_RE.findall(text):
        try:
            parsed = phonenumbers.parse(raw, "US")
            if phonenumbers.is_valid_number(parsed):
                formatted = phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.NATIONAL
                )
                phones.add(formatted)
        except phonenumbers.NumberParseException:
            continue
    return list(phones)


def _extract_address(soup: BeautifulSoup) -> str | None:
    """Try to pull a street address from structured data or common HTML patterns."""
    # Check JSON-LD
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            import json

            data = json.loads(script.string or "")
            if isinstance(data, list):
                data = data[0]
            addr = data.get("address", {})
            if isinstance(addr, dict):
                parts = [
                    addr.get("streetAddress", ""),
                    addr.get("addressLocality", ""),
                    addr.get("addressRegion", ""),
                    addr.get("postalCode", ""),
                ]
                full = ", ".join(p for p in parts if p)
                if full:
                    return full
        except Exception:
            continue

    # Check common microdata / class patterns
    for selector in [
        "[itemprop='address']",
        ".address",
        ".store-address",
        ".location-address",
    ]:
        el = soup.select_one(selector)
        if el:
            return el.get_text(" ", strip=True)

    return None


def scrape_store_website(url: str) -> dict:
    """Scrape a single liquor store site for contact info.

    Returns a dict with keys: emails, phones, address, contact_name.
    """
    session = requests.Session()
    _bypass_age_gate(session, url)

    result: dict = {
        "emails": [],
        "phones": [],
        "address": None,
        "contact_name": None,
    }

    # Scrape main page + common contact paths
    base = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    pages_to_try = [url] + [urljoin(base, p) for p in CONTACT_PATHS]

    all_emails: set[str] = set()
    all_phones: set[str] = set()

    for page_url in pages_to_try:
        soup = _get_page(page_url, session)
        if soup is None:
            continue

        text = soup.get_text(" ", strip=True)
        all_emails.update(_extract_emails(soup, text))
        all_phones.update(_extract_phones(text))

        if result["address"] is None:
            result["address"] = _extract_address(soup)

        time.sleep(0.5)  # be polite

    result["emails"] = sorted(all_emails)
    result["phones"] = sorted(all_phones)
    return result


def scrape_stores_from_results(search_results: list[dict]) -> list[dict]:
    """Given search results from google_search module, scrape each site.

    Merges contact info back into each result dict and returns the enriched
    list.
    """
    enriched: list[dict] = []
    total = len(search_results)

    for i, hit in enumerate(search_results, 1):
        print(f"  [{i}/{total}] Scraping {hit['url']} ...")
        try:
            contact = scrape_store_website(hit["url"])
            hit.update(contact)
        except Exception as exc:
            print(f"    [!] Failed: {exc}")
            hit.update({"emails": [], "phones": [], "address": None, "contact_name": None})

        enriched.append(hit)
        time.sleep(settings.scrape_delay_seconds)

    return enriched
