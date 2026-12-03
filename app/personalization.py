from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass
from email.utils import parseaddr
from pathlib import Path
from string import Formatter


@dataclass(frozen=True)
class EmailContent:
    """Final personalized email payload ready for SMTP delivery."""

    subject: str
    body: str
    fingerprint: str


SUBJECT_LINES = [
    "Exploring opportunities at {company}",
    "Interested in software/AI opportunities at {company}",
    "Sharing my profile for relevant openings at {company}",
    "Application for internship/full-time opportunities at {company}",
    "Interested in backend and AI roles at {company}",
    "Reaching out regarding opportunities at {company}",
]

GREETINGS = [
    "Hi {name},",
    "Hello {name},",
    "Dear {name},",
]

INTRO_LINES = [
    "I am a final year undergraduate at NIT Patna with strong problem-solving skills, reaching out to explore engineering opportunities at {company}.",
    "I am a final year student at NIT Patna looking for 2-month, 6-month, or full-time software roles, and I wanted to connect after following the work at {company}.",
    "As a final year student at NIT Patna, I am actively exploring upcoming software opportunities this summer or for 6-month stints at {company}.",
    "I am a final year undergraduate at NIT Patna with a strong foundation in backend and ML, reaching out to share my profile for 2-month, 6-month, or full-time roles at {company}.",
    "I am a software engineering candidate in my final year at NIT Patna looking for flexible 2-month to 6-month roles, and the work at {company} caught my attention."
]

VALUE_LINES = [
    "I have solved 1000+ DSA problems and built production-ready tools like a GenAI ATS Checker. I've attached my resume for your review.",
    "With 1000+ DSA problems solved and experience engineering scalable full-stack platforms using Next.js and Node.js, I am ready to contribute immediately. My resume is attached here for your review.",
    "I bring a strong algorithmic foundation—solving over 1000 DSA problems alongside hands-on experience developing end-to-end ML and backend solutions. Please find my resume attached.",
    "Having solved 1000+ DSA problems and built AI-driven platforms used by real users, I am comfortable jumping straight into production code. My resume is attached for your reference.",
    "I combine rigorous problem-solving skills (1000+ DSA problems) with full-stack and GenAI project experience to deliver scalable software. I have attached my resume for your reference."
]

CLOSING_LINES = [
    "Thank you for your time and consideration. I look forward to hearing from you.",
    "Thanks for taking a moment to review my profile. I would appreciate the opportunity to discuss any open roles.",
    "I appreciate your time and look forward to connecting with you.",
    "Thank you, and I hope to connect if there is a suitable opportunity.",
    "Thanks again for your consideration.",
]

SIGN_OFFS = [
    "Best regards,\n{sender_name}",
    "Regards,\n{sender_name}",
    "Sincerely,\n{sender_name}",
    "Warm regards,\n{sender_name}",
    "Thank you,\n{sender_name}",
]


class PersonalizationEngine:
    """Create human-sounding email variations while avoiding duplicates."""

    def __init__(self, seed: int | None = None) -> None:
        self._random = random.Random(seed)
        self._used_fingerprints: set[str] = set()

    def create_email(self, context: dict[str, str], max_attempts: int = 25) -> EmailContent:
        """Build a unique personalized subject/body for a contact.

        The engine retries different combinations before falling back to a
        deterministic variant with a short company-specific sentence.
        """
        for _ in range(max_attempts):
            content = self._compose(context)
            if self.remember_if_unique(content):
                return content

        fallback = self._compose_fallback(context)
        self._used_fingerprints.add(fallback.fingerprint)
        return fallback

    def create_variations(self, context: dict[str, str], count: int = 5) -> list[EmailContent]:
        """Generate multiple unique email drafts for preview or testing."""
        return [self.create_email(context) for _ in range(count)]

    def remember_if_unique(self, content: EmailContent) -> bool:
        """Track an email fingerprint and return False for duplicate bodies."""
        if content.fingerprint in self._used_fingerprints:
            return False
        self._used_fingerprints.add(content.fingerprint)
        return True

    def _compose(self, context: dict[str, str]) -> EmailContent:
        subject = personalize(self._random.choice(SUBJECT_LINES), context)
        body_parts = [
            personalize(self._random.choice(GREETINGS), context),
            "",
            personalize(self._random.choice(INTRO_LINES), context),
            personalize(self._random.choice(VALUE_LINES), context),
            "",
            personalize(self._random.choice(CLOSING_LINES), context),
            "",
            personalize(self._random.choice(SIGN_OFFS), context),
        ]
        body = "\n".join(body_parts)
        return EmailContent(subject=subject, body=body, fingerprint=content_fingerprint(subject, body))

    def _compose_fallback(self, context: dict[str, str]) -> EmailContent:
        company = context["company"]
        subject = personalize("Interest in opportunities with {company}", context)
        body = "\n".join(
            [
                personalize("Hi {name},", context),
                "",
                f"I came across {company} and wanted to share my resume for any role where my background may be useful.",
                "I know hiring priorities can change quickly, so I would appreciate being considered if there is a suitable opening now or later.",
                "",
                "Thank you for reviewing my profile.",
                "",
                personalize("Best regards,\n{sender_name}", context),
            ]
        )
        return EmailContent(subject=subject, body=body, fingerprint=content_fingerprint(subject, body))


def load_template(path: Path) -> tuple[str, str]:
    """Load a legacy template with the first line formatted as `Subject:`."""
    if not path.exists():
        raise FileNotFoundError(f"Email template not found: {path}")

    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    if not lines or not lines[0].lower().startswith("subject:"):
        raise ValueError("Template must start with a 'Subject:' line.")

    subject = lines[0].split(":", 1)[1].strip()
    body = "\n".join(lines[1:]).strip()
    return subject, body


def personalize(text: str, context: dict[str, str]) -> str:
    """Apply safe string formatting and report missing placeholders clearly."""
    missing = [
        field_name
        for _, field_name, _, _ in Formatter().parse(text)
        if field_name and field_name not in context
    ]
    if missing:
        raise KeyError(f"Missing template values: {', '.join(sorted(set(missing)))}")
    return text.format(**context)


def is_valid_email(email: str) -> bool:
    """Validate email format with parsing plus a conservative regex."""
    parsed_name, parsed_email = parseaddr(email)
    if parsed_name or parsed_email != email.strip():
        return False
    pattern = r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
    if not re.fullmatch(pattern, parsed_email):
        return False
    local_part, domain = parsed_email.rsplit("@", 1)
    return bool(local_part and len(local_part) <= 64 and len(domain) <= 253)


def build_context(row: dict, sender_name: str) -> dict[str, str]:
    """Create normalized personalization values from a CSV row."""
    full_name = str(row.get("name", "")).strip()
    first_name = full_name.split()[0] if full_name else "there"

    return {
        "name": first_name,
        "full_name": full_name or "there",
        "email": str(row.get("email", "")).strip(),
        "company": str(row.get("company", "")).strip() or "your organization",
        "role": str(row.get("role", "")).strip() or "HR team",
        "sender_name": sender_name,
    }


def content_fingerprint(subject: str, body: str) -> str:
    """Return a stable fingerprint used to detect duplicate email content."""
    normalized = " ".join(f"{subject} {body}".lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
