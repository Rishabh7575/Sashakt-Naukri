from __future__ import annotations

import socket
import ssl
import time
import mimetypes
import smtplib
from dataclasses import dataclass
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path


@dataclass(frozen=True)
class SendResult:
    success: bool
    error: str = ""
    attempts: int = 0
    status: str = "failed"


class EmailSender:
    def __init__(self, settings, logger):
        self.settings = settings
        self.logger = logger

    def send_email(self, recipient: str, subject: str, body: str, attachment_path: Path) -> SendResult:
        """Send one email with SMTP retry, TLS, timeout, and attachment checks."""
        attachment_error = self.validate_attachment(attachment_path)
        if attachment_error:
            return SendResult(False, attachment_error, attempts=0, status="failed")

        if self.settings.dry_run:
            self.logger.info("DRY_RUN enabled. Skipping SMTP send to %s", recipient)
            return SendResult(True, attempts=0, status="dry_run")

        if not all([self.settings.smtp_host, self.settings.email_address, self.settings.email_password]):
            return SendResult(False, "SMTP credentials are incomplete.", attempts=0, status="failed")

        message = self._build_message(recipient, subject, body, attachment_path)
        last_error = ""

        for attempt in range(1, self.settings.smtp_max_retries + 1):
            try:
                self._send_with_tls(message)
                return SendResult(True, attempts=attempt, status="sent")
            except smtplib.SMTPAuthenticationError as exc:
                return SendResult(False, f"SMTP authentication failed: {exc.smtp_error!r}", attempt, "failed")
            except smtplib.SMTPRecipientsRefused as exc:
                return SendResult(False, f"Recipient refused: {exc.recipients}", attempt, "failed")
            except smtplib.SMTPSenderRefused as exc:
                return SendResult(False, f"Sender refused: {exc.smtp_error!r}", attempt, "failed")
            except smtplib.SMTPDataError as exc:
                last_error = f"SMTP data error: {exc.smtp_error!r}"
            except (smtplib.SMTPException, TimeoutError, socket.timeout, OSError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            self.logger.warning(
                "SMTP attempt %s/%s failed for %s: %s",
                attempt,
                self.settings.smtp_max_retries,
                recipient,
                last_error,
            )
            if attempt < self.settings.smtp_max_retries:
                time.sleep(self.settings.smtp_retry_delay_seconds * attempt)

        return SendResult(False, last_error or "SMTP send failed.", self.settings.smtp_max_retries, "retry")

    def _send_with_tls(self, message: MIMEMultipart) -> None:
        """Open an SMTP session and require STARTTLS with certificate checks."""
        context = ssl.create_default_context()
        with smtplib.SMTP(
            self.settings.smtp_host,
            self.settings.smtp_port,
            timeout=self.settings.smtp_timeout_seconds,
        ) as server:
            server.ehlo()
            if not server.has_extn("starttls"):
                raise smtplib.SMTPException("SMTP server does not advertise STARTTLS support.")
            server.starttls(context=context)
            server.ehlo()
            server.login(self.settings.email_address, self.settings.email_password)
            server.send_message(message)

    def _build_message(self, recipient: str, subject: str, body: str, attachment_path: Path) -> MIMEMultipart:
        """Build a plain-text MIME email with the resume attached as a PDF."""
        message = MIMEMultipart()
        message["From"] = f"{self.settings.sender_name} <{self.settings.sender_email}>"
        message["To"] = recipient
        message["Subject"] = subject
        message.attach(MIMEText(body, "plain", "utf-8"))

        content_type, _ = mimetypes.guess_type(attachment_path)
        _, subtype = (content_type or "application/pdf").split("/", 1)
        with attachment_path.open("rb") as file_obj:
            attachment = MIMEApplication(file_obj.read(), _subtype=subtype)
        attachment.add_header(
            "Content-Disposition",
            "attachment",
            filename=attachment_path.name,
        )
        message.attach(attachment)
        return message

    def validate_attachment(self, attachment_path: Path) -> str:
        """Return an error message when the resume attachment is not sendable."""
        if not attachment_path.exists():
            return f"Attachment not found: {attachment_path}"
        if not attachment_path.is_file():
            return f"Attachment path is not a file: {attachment_path}"
        if attachment_path.suffix.lower() != ".pdf":
            return "Resume attachment must be a PDF file."
        attachment_size = attachment_path.stat().st_size
        max_bytes = self.settings.max_attachment_mb * 1024 * 1024
        if attachment_size <= 0:
            return "Resume attachment is empty."
        if attachment_size > max_bytes:
            return f"Resume attachment exceeds {self.settings.max_attachment_mb} MB."
        with attachment_path.open("rb") as file_obj:
            if file_obj.read(5) != b"%PDF-":
                return "Resume attachment does not look like a valid PDF."
        return ""
