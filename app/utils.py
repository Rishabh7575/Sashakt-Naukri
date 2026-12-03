from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    smtp_host: str
    smtp_port: int
    email_address: str
    email_password: str
    sender_email: str
    sender_name: str
    dry_run: bool
    test_mode: bool
    test_email: str
    batch_size: int
    min_delay_between_emails_seconds: int
    max_delay_between_emails_seconds: int
    delay_between_batches_seconds: int
    max_retries: int
    smtp_max_retries: int
    smtp_retry_delay_seconds: int
    smtp_timeout_seconds: int
    max_attachment_mb: int
    daily_send_limit: int
    data_file: Path
    sent_log_file: Path
    template_file: Path
    resume_file: Path
    log_file: Path
    log_level: str


INPUT_COLUMNS = {
    "name",
    "email",
    "company",
}

TRACKING_COLUMNS = {
    "role",
    "status",
    "last_sent_at",
    "attempts",
    "error",
}


def load_settings() -> Settings:
    """Load runtime settings from .env with conservative outreach defaults."""
    load_dotenv(PROJECT_ROOT / ".env")

    return Settings(
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        email_address=os.getenv("EMAIL_ADDRESS", os.getenv("SMTP_USERNAME", "")),
        email_password=os.getenv("EMAIL_PASSWORD", os.getenv("SMTP_PASSWORD", "")),
        sender_email=os.getenv("SENDER_EMAIL", os.getenv("EMAIL_ADDRESS", os.getenv("SMTP_USERNAME", ""))),
        sender_name=os.getenv("SENDER_NAME", "Your Name"),
        dry_run=_as_bool(os.getenv("DRY_RUN", "true")),
        test_mode=_as_bool(os.getenv("TEST_MODE", "false")),
        test_email=os.getenv("TEST_EMAIL", ""),
        batch_size=int(os.getenv("BATCH_SIZE", "10")),
        min_delay_between_emails_seconds=int(
            os.getenv("MIN_DELAY_BETWEEN_EMAILS_SECONDS", os.getenv("DELAY_BETWEEN_EMAILS_SECONDS", "45"))
        ),
        max_delay_between_emails_seconds=int(
            os.getenv("MAX_DELAY_BETWEEN_EMAILS_SECONDS", os.getenv("DELAY_BETWEEN_EMAILS_SECONDS", "120"))
        ),
        delay_between_batches_seconds=int(os.getenv("DELAY_BETWEEN_BATCHES_SECONDS", "900")),
        max_retries=int(os.getenv("MAX_RETRIES", "2")),
        smtp_max_retries=int(os.getenv("SMTP_MAX_RETRIES", "3")),
        smtp_retry_delay_seconds=int(os.getenv("SMTP_RETRY_DELAY_SECONDS", "30")),
        smtp_timeout_seconds=int(os.getenv("SMTP_TIMEOUT_SECONDS", "30")),
        max_attachment_mb=int(os.getenv("MAX_ATTACHMENT_MB", "10")),
        daily_send_limit=int(os.getenv("DAILY_SEND_LIMIT", "50")),
        data_file=PROJECT_ROOT / os.getenv("DATA_FILE", "data/hr_list.csv"),
        sent_log_file=PROJECT_ROOT / os.getenv("SENT_LOG_FILE", "data/sent_log.csv"),
        template_file=PROJECT_ROOT / os.getenv("TEMPLATE_FILE", "templates/email_template.txt"),
        resume_file=PROJECT_ROOT / os.getenv("RESUME_FILE", "resume/resume.pdf"),
        log_file=PROJECT_ROOT / os.getenv("LOG_FILE", "logs/app.log"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )


def _as_bool(value: str) -> bool:
    """Convert common environment variable boolean strings into bools."""
    return value.strip().lower() in {"1", "true", "yes", "on"}


def read_hr_data(path: Path) -> pd.DataFrame:
    """Read HR contacts and normalize tracking columns used by the sender.

    The source CSV only needs `name`, `email`, and `company`. Operational
    columns are created automatically so simple lead lists can be used without
    manual bookkeeping.
    """
    if not path.exists():
        raise FileNotFoundError(f"HR data file not found: {path}")

    ext = path.suffix.lower()
    if ext in ['.xlsx', '.xls']:
        df = pd.read_excel(path, keep_default_na=False)
    else:
        df = pd.read_csv(path, keep_default_na=False)
        
    df.columns = [column.strip().lower() for column in df.columns]

    missing = INPUT_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"Missing required CSV columns: {', '.join(sorted(missing))}")

    defaults = {
        "role": "",
        "status": "pending",
        "last_sent_at": "",
        "attempts": 0,
        "error": "",
    }
    for column, default in defaults.items():
        if column not in df.columns:
            df[column] = default

    for column in INPUT_COLUMNS | TRACKING_COLUMNS:
        df[column] = df[column].fillna("")

    df["status"] = df["status"].replace("", "pending")
    df["attempts"] = pd.to_numeric(df["attempts"], errors="coerce").fillna(0).astype(int)
    return df


def save_hr_data(df: pd.DataFrame, path: Path) -> None:
    """Persist HR contact and send-status data back to CSV or Excel."""
    path.parent.mkdir(parents=True, exist_ok=True)
    
    ext = path.suffix.lower()
    if ext in ['.xlsx', '.xls']:
        df.to_excel(path, index=False)
    else:
        df.to_csv(path, index=False)


def append_sent_log(path: Path, row: dict[str, str]) -> None:
    """Append a single outreach event to the send log CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = pd.read_csv(path, keep_default_na=False) if path.exists() else pd.DataFrame()
    updated = pd.concat([existing, pd.DataFrame([row])], ignore_index=True)
    updated.to_csv(path, index=False)


def read_sent_emails(path: Path) -> set[str]:
    """Return recipient emails already recorded as successfully sent."""
    if not path.exists():
        return set()

    log_df = pd.read_csv(path, keep_default_na=False)
    if "email" not in log_df.columns:
        return set()

    status_columns = [column for column in ["status", "delivery_status"] if column in log_df.columns]
    if not status_columns:
        return set()

    sent_mask = pd.Series(False, index=log_df.index)
    for column in status_columns:
        sent_mask = sent_mask | (log_df[column].astype(str).str.lower() == "sent")

    return {
        str(email).strip().lower()
        for email in log_df.loc[sent_mask, "email"].tolist()
        if str(email).strip()
    }


def sleep_with_log(seconds: int, logger, reason: str) -> None:
    """Sleep between sends while leaving an audit trail in the app log."""
    if seconds <= 0:
        return
    logger.info("Waiting %s seconds: %s", seconds, reason)
    time.sleep(seconds)


def sleep_random_email_delay(settings: Settings, logger) -> None:
    """Sleep a random amount between emails to avoid burst-like behavior."""
    lower = max(0, settings.min_delay_between_emails_seconds)
    upper = max(lower, settings.max_delay_between_emails_seconds)
    delay = random.randint(lower, upper)
    sleep_with_log(delay, logger, "random email throttle")
