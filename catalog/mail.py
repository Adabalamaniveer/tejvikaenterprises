"""Send email through Brevo's HTTPS API.

Render's free plan blocks the usual email (SMTP) ports, so this backend is used when BREVO_API_KEY is set.
Everything else in the site just calls Django's normal send_mail().
"""
import json
import logging
import urllib.error
import urllib.request
from email.utils import getaddresses, parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

API_URL = "https://api.brevo.com/v3/smtp/email"


def _contacts(addresses):
    return [{"email": email, **({"name": name} if name else {})} for name, email in getaddresses(addresses)]


class BrevoEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            name, email = parseaddr(message.from_email)
            if "@" not in email or email.endswith("@localhost"):
                # Brevo would only say "valid sender email required" – say what to fix instead.
                reason = (f"the sender address {message.from_email!r} isn't a real email. Set DJANGO_FROM_EMAIL in Render "
                          "to a sender verified in Brevo, e.g. Tejvika Enterprises <sales@tejvikaenterprises.in>")
                logger.error("Email to %s not sent: %s", message.to, reason)
                if not self.fail_silently:
                    raise RuntimeError(f"Email not sent – {reason}")
                continue
            payload = {
                "sender": {"email": email, **({"name": name} if name else {})},
                "to": _contacts(message.to),
                "subject": message.subject,
                "textContent": message.body,
            }
            if message.reply_to:
                payload["replyTo"] = _contacts(message.reply_to)[0]
            request = urllib.request.Request(
                API_URL,
                data=json.dumps(payload).encode(),
                headers={"api-key": settings.BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"},
            )
            try:
                urllib.request.urlopen(request, timeout=15).close()
                sent += 1
            except urllib.error.HTTPError as error:
                # Brevo explains the problem in the response body (bad key, unverified sender, blocked IP...).
                reason = f"HTTP {error.code}: {error.read().decode(errors='replace')}"
                logger.error("Brevo rejected email to %s: %s", message.to, reason)
                if not self.fail_silently:
                    raise RuntimeError(f"Brevo rejected the email – {reason}") from error
            except Exception:
                logger.exception("Brevo could not send email to %s", message.to)
                if not self.fail_silently:
                    raise
        return sent
