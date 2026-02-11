"""Search Google for liquor stores in New York regions and collect URLs."""

import time
import re
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

from tesso.config import settings

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    )
}

# Major regions / boroughs / cities across New York State
NY_REGIONS = [
    "Manhattan NY",
    "Brooklyn NY",
    "Queens NY",
    "Bronx NY",
    "Staten Island NY",
    "Long Island NY",
    "Westchester County NY",
    "Albany NY",
    "Buffalo NY",
    "Rochester NY",
    "Syracuse NY",
    "Yonkers NY",
    "White Plains NY",
    "New Rochelle NY",
    "Ithaca NY",
    "Saratoga Springs NY",
    "Poughkeepsie NY",
    "Utica NY",
    "Binghamton NY",
    "Kingston NY",
]


def search_liquor_stores(region: str, max_results: int | None = None) -> list[dict]:
    """Return a list of {name, url, snippet} dicts from a Google search for
    liquor stores in *region*.
    """
    if max_results is None:
        max_results = settings.max_results_per_search

    query = quote_plus(f"liquor store {region} website contact email")
    url = f"https://www.google.com/search?q={query}&num={max_results}"

    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "lxml")
    results: list[dict] = []

    for g in soup.select("div.g, div[data-hveid]"):
        link_tag = g.select_one("a[href^='http']")
        title_tag = g.select_one("h3")
        snippet_tag = g.select_one("div.VwiC3b, span.st, div[data-sncf]")

        if not link_tag or not title_tag:
            continue

        href = link_tag["href"]
        # Skip Google's own links, ads, maps, etc.
        if "google.com" in href:
            continue

        results.append(
            {
                "name": title_tag.get_text(strip=True),
                "url": href,
                "snippet": snippet_tag.get_text(strip=True) if snippet_tag else "",
            }
        )

        if len(results) >= max_results:
            break

    return results


def search_all_regions(
    regions: list[str] | None = None,
    max_per_region: int | None = None,
) -> list[dict]:
    """Search across all NY regions. Returns deduplicated results."""
    if regions is None:
        regions = NY_REGIONS
    if max_per_region is None:
        max_per_region = settings.max_results_per_search

    seen_urls: set[str] = set()
    all_results: list[dict] = []

    for region in regions:
        print(f"  Searching: liquor stores in {region} ...")
        try:
            hits = search_liquor_stores(region, max_results=max_per_region)
            for hit in hits:
                if hit["url"] not in seen_urls:
                    hit["region"] = region
                    seen_urls.add(hit["url"])
                    all_results.append(hit)
        except Exception as exc:
            print(f"  [!] Search failed for {region}: {exc}")

        time.sleep(settings.scrape_delay_seconds)

    print(f"  Found {len(all_results)} unique results across {len(regions)} regions.")
    return all_results
