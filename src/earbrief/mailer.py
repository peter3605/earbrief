"""Outgoing mail: an SMTP sender for sign-in links, and a fake for tests (EAR-54).

Why: accounts sign in by an emailed single-use link (DESIGN section 18.3), sent through SES's SMTP
interface. Standard library only. ``from_env`` returns ``None`` unless every required setting is
present, which is what keeps sign-in off in production until Peter sets them (EI-11). Error text
is never kept: an SMTP error can quote the recipient, and no log line may hold an email (EI-8).
"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Protocol

DEFAULT_PORT = 587


class MailError(Exception):
    """The message could not be sent. Carries no address or server text."""


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    def __init__(self, host: str, port: int, username: str, password: str, sender: str) -> None:
        self.host, self.port = host, port
        self.username, self.password, self.sender = username, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(self.username, self.password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError, ValueError) as exc:
            raise MailError(type(exc).__name__) from None


class FakeMailer:
    """Records what would have been sent. Never sends anything."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


def from_env() -> Mailer | None:
    host = os.environ.get("SMTP_HOST") or None
    username = os.environ.get("SMTP_USERNAME") or None
    password = os.environ.get("SMTP_PASSWORD") or None
    sender = os.environ.get("MAIL_FROM") or None
    if not (host and username and password and sender):
        return None
    try:
        port = int(os.environ.get("SMTP_PORT") or DEFAULT_PORT)
    except ValueError:
        return None
    return SmtpMailer(host, port, username, password, sender)
