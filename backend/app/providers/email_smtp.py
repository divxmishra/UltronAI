"""SMTP email adapter (local capture or Gmail), plus the shared email types."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings, get_settings
from app.providers.registry import Capability, default_registry

# Local capture for development and tests; refused in production by the registry.
SMTP_PROVIDER_ID = "smtp-local-capture"
SMTP_PROVIDERS = frozenset({"smtp-local-capture", "gmail-smtp"})


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str


class EmailSendError(Exception):
    def __init__(self, category: str, *, retryable: bool) -> None:
        super().__init__(category)
        self.category = category
        self.retryable = retryable


class EmailSender(Protocol):
    def send(self, message: OutgoingEmail) -> None: ...


class SmtpSender:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def send(self, message: OutgoingEmail) -> None:
        s = self.settings
        provider = s.email_provider if s.email_provider in SMTP_PROVIDERS else SMTP_PROVIDER_ID
        # Raises ProviderUnavailableError when not approved/allowed/killed.
        default_registry().require_usable(provider, Capability.EMAIL)
        msg = EmailMessage()
        msg["From"] = s.email_from
        msg["To"] = message.to
        msg["Subject"] = message.subject
        msg.set_content(message.text)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                if s.smtp_starttls:
                    smtp.starttls(context=ssl.create_default_context())
                if s.smtp_username:
                    smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
                smtp.send_message(msg)
        except smtplib.SMTPRecipientsRefused as exc:
            raise EmailSendError("recipient_refused", retryable=False) from exc
        except smtplib.SMTPAuthenticationError as exc:
            raise EmailSendError("smtp_auth_failed", retryable=False) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise EmailSendError("smtp_unreachable", retryable=True) from exc


def default_sender() -> EmailSender:
    """The sender for the configured provider (ULTRON_EMAIL_PROVIDER)."""
    settings = get_settings()
    if settings.email_provider == "brevo":
        from app.providers.email_brevo import BrevoSender

        return BrevoSender(settings)
    return SmtpSender(settings)
