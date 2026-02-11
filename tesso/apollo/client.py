"""Apollo.io API client for enriching liquor store leads with contact info
and syncing outreach status."""

import httpx

from tesso.config import settings

APOLLO_BASE = "https://api.apollo.io/v1"


class ApolloClient:
    """Thin wrapper around the Apollo.io REST API."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.apollo_api_key
        self.headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }

    # ------------------------------------------------------------------
    # Organization / domain enrichment
    # ------------------------------------------------------------------

    def enrich_organization(self, domain: str) -> dict | None:
        """Look up an organization by domain and return enriched data.

        Returns dict with keys like name, phone, email, address, etc.
        or None if not found.
        """
        resp = httpx.get(
            f"{APOLLO_BASE}/organizations/enrich",
            headers=self.headers,
            params={"api_key": self.api_key, "domain": domain},
            timeout=15,
        )
        if resp.status_code != 200:
            return None

        data = resp.json().get("organization")
        if not data:
            return None

        return {
            "apollo_id": data.get("id"),
            "name": data.get("name"),
            "phone": data.get("phone"),
            "website_url": data.get("website_url"),
            "linkedin_url": data.get("linkedin_url"),
            "primary_domain": data.get("primary_domain"),
            "city": data.get("city"),
            "state": data.get("state"),
            "postal_code": data.get("postal_code"),
            "street_address": data.get("street_address"),
            "industry": data.get("industry"),
            "estimated_num_employees": data.get("estimated_num_employees"),
        }

    # ------------------------------------------------------------------
    # People search — find decision-makers at a store
    # ------------------------------------------------------------------

    def search_people(
        self,
        domain: str,
        titles: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict]:
        """Search for people at a given domain.  Optionally filter by job
        title keywords (e.g. ['owner', 'manager', 'buyer']).
        """
        if titles is None:
            titles = ["owner", "manager", "buyer", "purchasing", "general manager"]

        body = {
            "api_key": self.api_key,
            "q_organization_domains": domain,
            "person_titles": titles,
            "page": 1,
            "per_page": limit,
        }

        resp = httpx.post(
            f"{APOLLO_BASE}/mixed_people/search",
            headers=self.headers,
            json=body,
            timeout=15,
        )
        if resp.status_code != 200:
            return []

        people = resp.json().get("people", [])
        return [
            {
                "apollo_id": p.get("id"),
                "first_name": p.get("first_name"),
                "last_name": p.get("last_name"),
                "name": p.get("name"),
                "title": p.get("title"),
                "email": p.get("email"),
                "phone": (p.get("phone_numbers") or [{}])[0].get("sanitized_number")
                if p.get("phone_numbers")
                else None,
                "linkedin_url": p.get("linkedin_url"),
                "city": p.get("city"),
                "state": p.get("state"),
            }
            for p in people
        ]

    # ------------------------------------------------------------------
    # Combined enrichment helper
    # ------------------------------------------------------------------

    def enrich_store(self, domain: str) -> dict:
        """Run both org enrichment and people search for a domain.

        Returns {org: {...}, people: [...]}.
        """
        org = self.enrich_organization(domain)
        people = self.search_people(domain)

        return {"org": org, "people": people}

    # ------------------------------------------------------------------
    # Contact creation (push leads into Apollo)
    # ------------------------------------------------------------------

    def create_contact(
        self,
        first_name: str,
        last_name: str,
        email: str,
        organization_name: str,
        title: str = "",
    ) -> dict | None:
        """Create a new contact in Apollo for CRM tracking."""
        body = {
            "api_key": self.api_key,
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "organization_name": organization_name,
            "title": title,
        }

        resp = httpx.post(
            f"{APOLLO_BASE}/contacts",
            headers=self.headers,
            json=body,
            timeout=15,
        )
        if resp.status_code in (200, 201):
            return resp.json().get("contact")
        return None
