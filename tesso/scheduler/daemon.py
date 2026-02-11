"""Background scheduler daemon that periodically runs follow-up and
reply-checking jobs using APScheduler."""

from apscheduler.schedulers.blocking import BlockingScheduler

from tesso.config import settings
from tesso.scheduler.follow_up import run_follow_ups, check_replies


def start_scheduler():
    """Start the background scheduler that:

    1. Checks for new replies every 30 minutes.
    2. Sends follow-up emails once per day (stores due for follow-up
       are those whose next_follow_up_at has passed).
    """
    scheduler = BlockingScheduler()

    # Check replies every 30 minutes
    scheduler.add_job(
        check_replies,
        "interval",
        minutes=30,
        id="check_replies",
        name="Check Gmail for new replies",
    )

    # Run follow-ups every 6 hours (catches stores whose follow-up date
    # has arrived)
    scheduler.add_job(
        run_follow_ups,
        "interval",
        hours=6,
        id="send_follow_ups",
        name="Send scheduled follow-up emails",
    )

    print("=" * 60)
    print("  Tesso Outreach Scheduler — Running")
    print(f"  Follow-up interval: every {settings.follow_up_days} day(s)")
    print(f"  Max follow-ups per store: {settings.max_follow_ups}")
    print("  Reply check: every 30 minutes")
    print("  Follow-up sweep: every 6 hours")
    print("=" * 60)
    print("  Press Ctrl+C to stop.\n")

    # Run both once immediately on start
    check_replies()
    run_follow_ups()

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\nScheduler stopped.")
