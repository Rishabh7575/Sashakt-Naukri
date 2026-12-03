from __future__ import annotations

import time

import schedule

from app.logger import setup_logger
from app.main import run_outreach
from app.utils import load_settings


def start_scheduler() -> None:
    settings = load_settings()
    logger = setup_logger(settings.log_file, settings.log_level)

    schedule.every().day.at("09:30").do(run_outreach)
    logger.info("Scheduler started. Outreach job is scheduled daily at 09:30.")

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    start_scheduler()
