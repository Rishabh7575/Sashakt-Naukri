from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

# Ensure app directory is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_sender import EmailSender
from logger import setup_logger
from personalization import PersonalizationEngine, build_context, is_valid_email
from terminal import Color, print_status
from utils import (
    append_sent_log,
    load_settings,
    read_hr_data,
    read_sent_emails,
    save_hr_data,
    sleep_random_email_delay,
    sleep_with_log,
)


SENDABLE_STATUSES = {"pending", "failed", "retry"}
FINAL_STATUSES = {"sent", "dry_run", "opted_out", "do_not_contact", "invalid"}


@dataclass
class OutreachAnalytics:
    """Simple run-level analytics for logs and CLI output."""

    total_emails: int = 0
    sent: int = 0
    failed: int = 0
    pending: int = 0
    skipped: int = 0


def run_outreach(settings_override=None, should_stop=None, progress_callback=None) -> OutreachAnalytics:
    """Run one outreach cycle from CSV load through status persistence."""
    settings = settings_override or load_settings()
    logger = setup_logger(settings.log_file, settings.log_level)
    lock_path = settings.log_file.parent / "outreach.lock"
    lock_handle = _acquire_run_lock(lock_path)
    if lock_handle is None:
        logger.warning("Another outreach run is already active. Skipping this run.")
        print_status("Another outreach run is already active. Stop it before starting again.", Color.YELLOW)
        return OutreachAnalytics()

    logger.info(
        "Starting HR outreach automation. dry_run=%s test_mode=%s",
        settings.dry_run,
        settings.test_mode,
    )
    print_status(_mode_label(settings), Color.BOLD)

    df = read_hr_data(settings.data_file)
    sent_log_emails = read_sent_emails(settings.sent_log_file)
    personalization = PersonalizationEngine()
    sender = EmailSender(settings, logger)
    analytics = OutreachAnalytics(total_emails=len(df))

    resume_error = sender.validate_attachment(settings.resume_file)
    if resume_error:
        logger.error("Resume validation failed: %s", resume_error)
        print_status(f"Resume validation failed: {resume_error}", Color.RED)
        analytics.failed = len(df)
        _release_run_lock(lock_handle, lock_path)
        return analytics

    sent_count = 0
    processed_in_batch = 0
    seen_emails: set[str] = set()
    test_attempted = False

    for index, row in df.iterrows():
        status = str(row["status"]).strip().lower()
        attempts = int(row["attempts"])
        raw_email = str(row["email"]).strip()
        normalized_email = raw_email.lower()
        timestamp = datetime.now().isoformat(timespec="seconds")

        if sent_count >= settings.daily_send_limit:
            logger.warning("Daily send limit reached: %s", settings.daily_send_limit)
            break
        if should_stop and should_stop():
            logger.warning("Outreach run stopped by user request.")
            break
        if settings.test_mode and test_attempted:
            break

        if normalized_email in seen_emails:
            _record_result(df, index, settings, timestamp, row, "duplicate", "Duplicate email in HR CSV")
            _emit_progress(progress_callback, raw_email, "skipped", "Duplicate email in HR CSV")
            analytics.skipped += 1
            logger.warning("Duplicate HR email skipped: %s", raw_email)
            continue
        if normalized_email:
            seen_emails.add(normalized_email)

        if status in FINAL_STATUSES or status not in SENDABLE_STATUSES:
            _emit_progress(progress_callback, raw_email, "skipped", f"Existing status: {status}")
            logger.info("Skipping %s because current row status is '%s'.", raw_email, status)
            analytics.skipped += 1
            continue

        if attempts > settings.max_retries:
            df.at[index, "status"] = "failed"
            df.at[index, "error"] = "Max retries exceeded"
            _emit_progress(progress_callback, raw_email, "failed", "Max retries exceeded")
            analytics.failed += 1
            continue

        context = build_context(row.to_dict(), settings.sender_name)
        recipient = settings.test_email.strip() if settings.test_mode else context["email"]

        if normalized_email in sent_log_emails:
            _record_result(
                df,
                index,
                settings,
                timestamp,
                row,
                "sent",
                "Already marked sent in logs",
                delivery_status="skipped",
            )
            _emit_progress(progress_callback, raw_email, "skipped", "Already marked sent in logs")
            analytics.skipped += 1
            logger.info("Email skipped because it is already marked sent in logs: %s", raw_email)
            continue

        if not is_valid_email(raw_email):
            _record_result(df, index, settings, timestamp, row, "invalid", "Invalid HR email address")
            _emit_progress(progress_callback, raw_email, "failed", "Invalid HR email address")
            analytics.failed += 1
            logger.warning("Invalid HR email skipped: %s", raw_email)
            continue

        if settings.test_mode and not is_valid_email(recipient):
            _record_result(df, index, settings, timestamp, row, "failed", "Invalid TEST_EMAIL value")
            _emit_progress(progress_callback, raw_email, "failed", "Invalid TEST_EMAIL value")
            analytics.failed += 1
            logger.error("Invalid TEST_EMAIL value: %s", recipient)
            continue

        email_content = personalization.create_email(context)
        subject = email_content.subject
        body = email_content.body

        logger.info("Sending email to %s (%s)", context["name"], recipient)
        if settings.test_mode:
            logger.info("TEST_MODE enabled. Original recipient %s redirected to %s", raw_email, recipient)
        result = sender.send_email(recipient, subject, body, settings.resume_file)
        test_attempted = settings.test_mode
        delivery_timestamp = datetime.now().isoformat(timespec="seconds")

        attempts += 1
        df.at[index, "attempts"] = attempts
        df.at[index, "last_sent_at"] = delivery_timestamp

        if result.success:
            status_value = "dry_run" if result.status == "dry_run" else "sent"
            error = ""
            sent_count += 1
            processed_in_batch += 1
            analytics.sent += 1
            logger.info(
                "Email delivery completed for %s. status=%s smtp_attempts=%s",
                recipient,
                result.status,
                result.attempts,
            )
        else:
            status_value = "retry" if attempts <= settings.max_retries else "failed"
            error = result.error
            if status_value == "failed":
                analytics.failed += 1
            logger.error(
                "Email failed for %s. delivery_status=%s smtp_attempts=%s reason=%s",
                recipient,
                result.status,
                result.attempts,
                error,
            )

        _record_result(
            df,
            index,
            settings,
            delivery_timestamp,
            row,
            status_value,
            error,
            subject=subject,
            fingerprint=email_content.fingerprint,
            delivery_status=result.status,
            smtp_attempts=result.attempts,
        )
        save_hr_data(df, settings.data_file)
        _emit_progress(progress_callback, raw_email, status_value, error or result.status)

        if sent_count >= settings.daily_send_limit:
            logger.warning("Daily send limit reached: %s", settings.daily_send_limit)
            break

        if processed_in_batch >= settings.batch_size:
            processed_in_batch = 0
            sleep_with_log(settings.delay_between_batches_seconds, logger, "batch throttle")
        else:
            sleep_random_email_delay(settings, logger)

    save_hr_data(df, settings.data_file)
    analytics.pending += int(df["status"].astype(str).str.lower().isin(SENDABLE_STATUSES).sum())
    logger.info("Outreach run completed. analytics=%s", analytics)
    _print_analytics(analytics)
    _release_run_lock(lock_handle, lock_path)
    return analytics


def _emit_progress(progress_callback, email: str, status: str, message: str) -> None:
    """Notify optional dashboard integrations about recipient-level progress."""
    if progress_callback:
        progress_callback(
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "email": email,
                "status": status,
                "message": message,
            }
        )


def _is_pid_alive(pid: int) -> bool:
    """Check if a process ID is currently running on the system."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        synchronize = 0x00100000
        process = kernel32.OpenProcess(synchronize, False, pid)
        if process != 0:
            kernel32.CloseHandle(process)
            return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _acquire_run_lock(lock_path):
    """Create an exclusive lock file so two send loops cannot run together."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(handle, str(os.getpid()).encode("utf-8"))
        return handle
    except FileExistsError:
        try:
            raw_pid = lock_path.read_text(encoding="utf-8").strip()
            if raw_pid.isdigit() and not _is_pid_alive(int(raw_pid)):
                lock_path.unlink(missing_ok=True)
                handle = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(handle, str(os.getpid()).encode("utf-8"))
                return handle
        except Exception:
            pass
        return None


def _release_run_lock(lock_handle, lock_path) -> None:
    """Release the outreach run lock."""
    try:
        os.close(lock_handle)
    except OSError:
        pass
    try:
        lock_path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass


def _record_result(
    df,
    index,
    settings,
    timestamp: str,
    row,
    status: str,
    error: str,
    subject: str = "",
    fingerprint: str = "",
    delivery_status: str = "",
    smtp_attempts: int = 0,
) -> None:
    """Update the contact row and append a clean event to the send log."""
    df.at[index, "status"] = status
    df.at[index, "error"] = error
    append_sent_log(
        settings.sent_log_file,
        {
            "timestamp": timestamp,
            "email": str(row["email"]),
            "name": str(row["name"]),
            "company": str(row["company"]),
            "status": status,
            "delivery_status": delivery_status or status,
            "sent_time": timestamp if (delivery_status or status) in {"sent", "dry_run"} else "",
            "subject": subject,
            "fingerprint": fingerprint,
            "smtp_attempts": str(smtp_attempts),
            "failure_reason": error,
        },
    )


def build_cli_parser() -> argparse.ArgumentParser:
    """Create the command-line interface for dry-run, test, and production modes."""
    parser = argparse.ArgumentParser(description="AI-powered HR outreach automation")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Simulate sending without SMTP delivery.")
    mode.add_argument("--production", action="store_true", help="Send real emails using Gmail SMTP.")
    parser.add_argument("--test-email", help="Send all eligible outreach to this single test inbox.")
    parser.add_argument("--no-delay", action="store_true", help="Disable email and batch delays for testing.")
    return parser


def settings_from_cli(args: argparse.Namespace):
    """Apply CLI overrides while preserving .env defaults."""
    settings = load_settings()
    if args.dry_run:
        settings = replace(settings, dry_run=True)
    if args.production:
        settings = replace(settings, dry_run=False)
    if args.test_email:
        settings = replace(settings, test_mode=True, test_email=args.test_email)
    if args.no_delay:
        settings = replace(
            settings,
            min_delay_between_emails_seconds=0,
            max_delay_between_emails_seconds=0,
            delay_between_batches_seconds=0,
        )
    return settings


def _mode_label(settings) -> str:
    if settings.test_mode:
        return f"Running in TEST MODE -> {settings.test_email}"
    if settings.dry_run:
        return "Running in DRY-RUN MODE"
    return "Running in PRODUCTION MODE"


def _print_analytics(analytics: OutreachAnalytics) -> None:
    print_status("\nOutreach analytics", Color.BOLD)
    print_status(f"Total emails: {analytics.total_emails}", Color.CYAN)
    print_status(f"Sent: {analytics.sent}", Color.GREEN)
    print_status(f"Failed: {analytics.failed}", Color.RED if analytics.failed else Color.GREEN)
    print_status(f"Pending: {analytics.pending}", Color.YELLOW)
    print_status(f"Skipped: {analytics.skipped}", Color.YELLOW)


if __name__ == "__main__":
    cli_args = build_cli_parser().parse_args()
    run_outreach(settings_from_cli(cli_args))
