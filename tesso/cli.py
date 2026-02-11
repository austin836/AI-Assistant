"""Tesso Outreach CLI — main entry point.

Usage:
    python -m tesso.cli discover       Search & scrape liquor stores in NY
    python -m tesso.cli enrich         Enrich stores with Apollo data
    python -m tesso.cli outreach       Send initial outreach emails
    python -m tesso.cli follow-up      Send pending follow-up emails now
    python -m tesso.cli check-replies  Check Gmail for new replies now
    python -m tesso.cli schedule       Start the background scheduler daemon
    python -m tesso.cli status         Show outreach pipeline status
    python -m tesso.cli confirm        Confirm a meeting for a store
    python -m tesso.cli list-stores    List all stores in the database
"""

import datetime
from urllib.parse import urlparse

import click
from rich.console import Console
from rich.table import Table

from tesso.config import settings
from tesso.db.models import init_db, get_session, Store, OutreachStatus

console = Console()


@click.group()
def cli():
    """Tesso — Automated liquor store outreach for premium Tequila Espresso Martini."""
    init_db()


# ------------------------------------------------------------------
# discover — find liquor stores in NY
# ------------------------------------------------------------------


@cli.command()
@click.option("--regions", "-r", multiple=True, help="Specific regions to search (default: all NY)")
@click.option("--max-per-region", "-n", default=None, type=int, help="Max results per region")
def discover(regions, max_per_region):
    """Search Google for liquor stores in NY and scrape their contact info."""
    from tesso.scraper.google_search import search_all_regions, NY_REGIONS
    from tesso.scraper.site_scraper import scrape_stores_from_results

    region_list = list(regions) if regions else NY_REGIONS

    console.print("\n[bold cyan]Step 1:[/] Searching Google for liquor stores...\n")
    results = search_all_regions(regions=region_list, max_per_region=max_per_region)

    console.print(f"\n[bold cyan]Step 2:[/] Scraping {len(results)} websites for contact info...\n")
    enriched = scrape_stores_from_results(results)

    # Save to database
    db = get_session()
    added = 0
    skipped = 0

    for store_data in enriched:
        # Check for duplicate by URL
        existing = db.query(Store).filter_by(website=store_data["url"]).first()
        if existing:
            skipped += 1
            continue

        emails = store_data.get("emails", [])
        phones = store_data.get("phones", [])

        store = Store(
            name=store_data.get("name", "Unknown Store"),
            website=store_data["url"],
            email=emails[0] if emails else None,
            phone=phones[0] if phones else None,
            address=store_data.get("address"),
            city=store_data.get("region", ""),
            state="NY",
        )
        db.add(store)
        added += 1

    db.commit()
    db.close()

    console.print(f"\n[bold green]Done![/] Added {added} new stores, skipped {skipped} duplicates.\n")


# ------------------------------------------------------------------
# enrich — use Apollo to fill in missing data
# ------------------------------------------------------------------


@cli.command()
@click.option("--limit", "-l", default=50, help="Max stores to enrich")
def enrich(limit):
    """Enrich stores with Apollo.io data (org info + decision-maker contacts)."""
    from tesso.apollo.client import ApolloClient

    if not settings.apollo_api_key:
        console.print("[red]Error:[/] APOLLO_API_KEY not set in .env")
        return

    apollo = ApolloClient()
    db = get_session()

    stores = (
        db.query(Store)
        .filter(Store.apollo_id.is_(None), Store.website.isnot(None))
        .limit(limit)
        .all()
    )

    console.print(f"\n[bold cyan]Enriching {len(stores)} stores via Apollo...[/]\n")

    enriched_count = 0
    for store in stores:
        domain = urlparse(store.website).netloc
        if not domain:
            continue

        console.print(f"  Enriching: {store.name} ({domain})")
        data = apollo.enrich_store(domain)

        org = data.get("org")
        if org:
            store.apollo_id = org.get("apollo_id")
            store.apollo_domain = org.get("primary_domain")
            if not store.phone and org.get("phone"):
                store.phone = org["phone"]
            if not store.address and org.get("street_address"):
                store.address = org["street_address"]
                store.city = org.get("city", store.city)
                store.zip_code = org.get("postal_code")

        people = data.get("people", [])
        if people:
            best = people[0]
            if not store.email and best.get("email"):
                store.email = best["email"]
            if not store.contact_name and best.get("name"):
                store.contact_name = best["name"]
            if not store.phone and best.get("phone"):
                store.phone = best["phone"]

        db.add(store)
        enriched_count += 1

    db.commit()
    db.close()
    console.print(f"\n[bold green]Done![/] Enriched {enriched_count} stores.\n")


# ------------------------------------------------------------------
# outreach — send initial emails
# ------------------------------------------------------------------


@cli.command()
@click.option("--limit", "-l", default=20, help="Max emails to send in this batch")
@click.option("--dry-run", is_flag=True, help="Preview emails without sending")
def outreach(limit, dry_run):
    """Send initial outreach emails to stores that haven't been contacted yet."""
    from tesso.outreach.engine import send_outreach_email
    from tesso.gmail.client import GmailClient

    db = get_session()
    pending = (
        db.query(Store)
        .filter_by(status=OutreachStatus.PENDING.value)
        .filter(Store.email.isnot(None), Store.email != "")
        .limit(limit)
        .all()
    )

    console.print(f"\n[bold cyan]Sending outreach to {len(pending)} store(s)...[/]\n")

    if dry_run:
        for store in pending:
            console.print(f"  [DRY RUN] Would email: {store.email} ({store.name})")
        db.close()
        return

    gmail = GmailClient()
    sent = 0
    for store in pending:
        if send_outreach_email(store, gmail):
            sent += 1

    db.close()
    console.print(f"\n[bold green]Done![/] Sent {sent} initial outreach emails.\n")


# ------------------------------------------------------------------
# follow-up — manually trigger follow-ups now
# ------------------------------------------------------------------


@cli.command("follow-up")
def follow_up():
    """Send follow-up emails to all stores that are due."""
    from tesso.scheduler.follow_up import run_follow_ups

    count = run_follow_ups()
    console.print(f"[bold green]Sent {count} follow-up email(s).[/]")


# ------------------------------------------------------------------
# check-replies — manually check for replies
# ------------------------------------------------------------------


@cli.command("check-replies")
def check_replies_cmd():
    """Check Gmail for new replies and update store statuses."""
    from tesso.scheduler.follow_up import check_replies

    stats = check_replies()
    console.print(f"[bold green]Processed {stats['processed']} reply/replies.[/]")
    console.print(f"  Positive: {stats['positive']}, Negative: {stats['negative']}, "
                  f"Meetings: {stats['meetings']}, Neutral: {stats['neutral']}")


# ------------------------------------------------------------------
# schedule — start background daemon
# ------------------------------------------------------------------


@cli.command()
def schedule():
    """Start the background scheduler (follow-ups + reply monitoring)."""
    from tesso.scheduler.daemon import start_scheduler

    start_scheduler()


# ------------------------------------------------------------------
# confirm — confirm a meeting
# ------------------------------------------------------------------


@cli.command()
@click.argument("store_id", type=int)
@click.argument("meeting_time", type=str)
@click.option("--notes", "-n", default="", help="Additional meeting notes")
def confirm(store_id, meeting_time, notes):
    """Confirm a meeting with a store.

    STORE_ID: Database ID of the store.
    MEETING_TIME: Date/time string, e.g. '2025-02-15 14:00'
    """
    from tesso.outreach.engine import send_meeting_confirmation

    db = get_session()
    store = db.query(Store).filter_by(id=store_id).first()

    if not store:
        console.print(f"[red]Store ID {store_id} not found.[/]")
        return

    try:
        store.meeting_time = datetime.datetime.strptime(meeting_time, "%Y-%m-%d %H:%M")
    except ValueError:
        console.print("[red]Invalid date format. Use: YYYY-MM-DD HH:MM[/]")
        return

    if notes:
        store.meeting_notes = notes

    db.add(store)
    db.commit()

    send_meeting_confirmation(store)
    db.close()
    console.print(f"[bold green]Meeting confirmed for {store.name} at {meeting_time}.[/]")


# ------------------------------------------------------------------
# status — dashboard view
# ------------------------------------------------------------------


@cli.command()
def status():
    """Show a summary of the outreach pipeline."""
    db = get_session()

    table = Table(title="Tesso Outreach Pipeline Status")
    table.add_column("Status", style="cyan")
    table.add_column("Count", justify="right", style="bold")

    for s in OutreachStatus:
        count = db.query(Store).filter_by(status=s.value).count()
        table.add_row(s.value.replace("_", " ").title(), str(count))

    total = db.query(Store).count()
    with_email = db.query(Store).filter(Store.email.isnot(None), Store.email != "").count()
    table.add_row("─" * 20, "─" * 5)
    table.add_row("Total Stores", str(total))
    table.add_row("With Email", str(with_email))

    console.print()
    console.print(table)
    console.print()

    # Show upcoming follow-ups
    now = datetime.datetime.utcnow()
    upcoming = (
        db.query(Store)
        .filter(Store.next_follow_up_at.isnot(None), Store.next_follow_up_at > now)
        .order_by(Store.next_follow_up_at)
        .limit(10)
        .all()
    )

    if upcoming:
        fu_table = Table(title="Upcoming Follow-Ups (next 10)")
        fu_table.add_column("Store", style="cyan")
        fu_table.add_column("Email")
        fu_table.add_column("Follow-Up #", justify="right")
        fu_table.add_column("Scheduled", style="yellow")

        for store in upcoming:
            fu_table.add_row(
                store.name,
                store.email or "—",
                str(store.follow_up_count),
                store.next_follow_up_at.strftime("%Y-%m-%d %H:%M") if store.next_follow_up_at else "—",
            )

        console.print(fu_table)
        console.print()

    # Show confirmed meetings
    meetings = (
        db.query(Store)
        .filter_by(status=OutreachStatus.MEETING_CONFIRMED.value)
        .order_by(Store.meeting_time)
        .all()
    )

    if meetings:
        m_table = Table(title="Confirmed Meetings")
        m_table.add_column("Store", style="cyan")
        m_table.add_column("Contact")
        m_table.add_column("Date/Time", style="green")
        m_table.add_column("Notes")

        for store in meetings:
            m_table.add_row(
                store.name,
                store.contact_name or "—",
                store.meeting_time.strftime("%Y-%m-%d %H:%M") if store.meeting_time else "—",
                store.meeting_notes or "",
            )

        console.print(m_table)
        console.print()

    db.close()


# ------------------------------------------------------------------
# list-stores
# ------------------------------------------------------------------


@cli.command("list-stores")
@click.option("--status-filter", "-s", default=None, help="Filter by status")
@click.option("--limit", "-l", default=50, help="Max stores to show")
def list_stores(status_filter, limit):
    """List all stores in the database."""
    db = get_session()

    query = db.query(Store)
    if status_filter:
        query = query.filter_by(status=status_filter)

    stores = query.order_by(Store.created_at.desc()).limit(limit).all()

    table = Table(title=f"Stores ({len(stores)} shown)")
    table.add_column("ID", justify="right", style="dim")
    table.add_column("Name", style="cyan")
    table.add_column("Email")
    table.add_column("Phone")
    table.add_column("City")
    table.add_column("Status", style="yellow")
    table.add_column("Follow-Ups", justify="right")

    for store in stores:
        table.add_row(
            str(store.id),
            store.name[:40],
            store.email or "—",
            store.phone or "—",
            store.city or "—",
            store.status,
            str(store.follow_up_count),
        )

    console.print()
    console.print(table)
    console.print()
    db.close()


if __name__ == "__main__":
    cli()
