"""Private Gmail delivery, with no third-party API or automatic SMTP retries."""
import json
import os
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import url_clean

FILE = ".env.email"
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_\x60{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")


@dataclass(frozen=True)
class MailSettings:
    sender: str
    recipient: str
    password: str = field(repr=False)

    def __post_init__(self):
        if not all(isinstance(v, str) and ADDRESS.fullmatch(v)
                   for v in (self.sender, self.recipient)):
            raise ValueError("Enter valid single email addresses.")
        if not self.sender.lower().endswith("@gmail.com"):
            raise ValueError("Use a personal Gmail sender address.")
        if not isinstance(self.password, str) or not re.fullmatch(r"[A-Za-z0-9]{16}", self.password):
            raise ValueError("Use a 16-character Google app password, not your normal password.")


def load_settings(root):
    path = Path(root) / FILE
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("Email credential file must be a private regular file (chmod 600).")
    try:
        raw = json.loads(path.read_text())
        return MailSettings(raw["sender"], raw["recipient"], raw["password"])
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError("Email configuration is invalid. Run setup_email.py again.") from None


def save_settings(root, settings):
    path = Path(root) / FILE
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            os.fchmod(f.fileno(), 0o600)
            json.dump({"sender": settings.sender, "recipient": settings.recipient,
                       "password": settings.password}, f)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def send_mail(settings, subject, body):
    msg = EmailMessage()
    msg["From"] = settings.sender
    msg["To"] = settings.recipient
    msg["Subject"] = subject
    msg.set_content(body)
    # Fixed TLS endpoint; untrusted listings cannot modify the recipient or headers.
    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=25, context=ssl.create_default_context())
    try:
        smtp.login(settings.sender, settings.password)
        refused = smtp.send_message(msg, from_addr=settings.sender, to_addrs=[settings.recipient])
        if refused:
            raise smtplib.SMTPException("Recipient refused")
    finally:
        try:
            smtp.close()
        except OSError:
            pass


def error_label(exc):
    # Never include SMTP responses, addresses or secrets in logs.
    code = getattr(exc, "smtp_code", None)
    return type(exc).__name__ + (f" (SMTP {code})" if isinstance(code, int) else "")


def digest(leads):
    jobs = [lead for lead in leads if lead.kind == "job"]
    funding = [lead for lead in leads if lead.kind == "funding"]
    subject = f"JOB RADAR | {len(jobs)} new jobs"
    if funding:
        subject += f" + {len(funding)} startup signals"
    lines = ["New opportunities from your hourly scan.",
             "Advertised information is not independently verified. Confirm vacancy, eligibility and pay before applying.",
             ""]
    for title, group in (("JOBS", jobs), ("STARTUP SIGNALS — not confirmed vacancies", funding)):
        if not group:
            continue
        lines.extend([title, "=" * 38])
        for n, lead in enumerate(group, 1):
            lines.append(f"{n}. {lead.title} — {lead.company or 'Employer unlisted'}")
            if lead.kind == "job":
                lines.extend([f"Location: {lead.eligibility}", f"Pay: {lead.salary or 'Not disclosed'} | {lead.pay_status}"])
                if lead.monthly_inr is not None:
                    lines.append(f"Advertised monthly lower bound: INR {lead.monthly_inr:,} before deductions")
                lines.append("Matching skills: " + (", ".join(lead.skills) or "Not established"))
            else:
                lines.append(lead.funding_status)
            lines.append(f"Source: {lead.source} | Date: {lead.posted[:10] or 'Unknown'}")
            lines.append("Listing: " + (url_clean(lead.url) or "Unavailable"))
            for evidence in lead.evidence:
                link = url_clean(evidence.get("url", ""))
                if evidence.get("type") == "application instructions" and link and link != url_clean(lead.url):
                    lines.append("Application instructions: " + link)
            lines.extend([f"Lead key: {lead.key}", ""])
    lines.append("No applications or recruiter messages have been sent. This digest is for your review.")
    return subject, "\n".join(lines)
