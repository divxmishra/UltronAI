"""Brevo transactional email over HTTPS (decision 0020).

Used where outbound SMTP is blocked (Render free web services). The only code that talks to
Brevo. Sends the recipient address, subject and plain-text body; nothing is logged except a
short error category.

API (developers.brevo.com/reference/sendtransacemail, checked 2026-12-29):
POST https://api.brevo.com/v3/smtp/email, header ``api-key``, JSON body; 201 on success.
"""

from __future__ import annotations

import html
import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from app.core.config import Settings, get_settings
from app.providers.email_smtp import EmailSendError, OutgoingEmail
from app.providers.registry import Capability, default_registry

BREVO_PROVIDER_ID = "brevo"
ENDPOINT = "https://api.brevo.com/v3/smtp/email"
TIMEOUT_SECONDS = 10


def _sender(value: str) -> dict[str, str]:
    name, address = parseaddr(value)
    if not address or "@" not in address:
        raise EmailSendError("sender_not_configured", retryable=False)
    return {"email": address, "name": name[:70]} if name else {"email": address}


def _html(text: str) -> str:
    # Brevo requires htmlContent; this is the same plain text, escaped, with line breaks.
    return "<p>" + html.escape(text).replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"


class BrevoSender:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def send(self, message: OutgoingEmail) -> None:
        # Raises ProviderUnavailableError when not approved/allowed/killed/keyless.
        default_registry().require_usable(BREVO_PROVIDER_ID, Capability.EMAIL)
        body = json.dumps(
            {
                "sender": _sender(self.settings.email_from),
                "to": [{"email": message.to}],
                "subject": message.subject,
                "textContent": message.text,
                "htmlContent": _html(message.text),
            }
        ).encode()
        req = urllib.request.Request(
            ENDPOINT,
            data=body,
            method="POST",
            headers={
                "api-key": self.settings.brevo_api_key.get_secret_value(),
                "content-type": "application/json",
                "accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
                if resp.status not in (200, 201, 202):
                    raise EmailSendError(f"brevo_status_{resp.status}", retryable=True)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise EmailSendError("brevo_auth_failed", retryable=False) from exc
            if exc.code == 429 or exc.code >= 500:
                raise EmailSendError(f"brevo_status_{exc.code}", retryable=True) from exc
            raise EmailSendError(f"brevo_rejected_{exc.code}", retryable=False) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise EmailSendError("brevo_unreachable", retryable=True) from exc
