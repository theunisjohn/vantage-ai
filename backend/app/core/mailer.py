"""Outbound mail via the admin-configured SMTP settings.

Settings live in the encrypted secrets vault under ``smtp.*`` (managed on
Config & Settings → Settings). smtplib is synchronous, so the async wrapper
pushes sends through ``asyncio.to_thread``.
"""

import asyncio
import smtplib
from email.message import EmailMessage

from app.core.logger import get_logger
from app.core.secrets_vault import get_secret

logger = get_logger("CORE/MAILER")

_SEND_TIMEOUT_SECONDS = 15


class MailerError(RuntimeError):
    """SMTP is unconfigured, unreachable, or rejected the message."""


def _send_sync(to: str, subject: str, body: str) -> None:
    host = str(get_secret("smtp.host", "") or "").strip()
    if not host:
        raise MailerError(
            "SMTP is not configured — set the server under Config & Settings → Settings."
        )
    port = int(get_secret("smtp.port", 587) or 587)
    username = str(get_secret("smtp.username", "") or "")
    password = str(get_secret("smtp.password", "") or "")
    use_tls = bool(get_secret("smtp.use_tls", True))
    from_address = str(get_secret("smtp.from_address", "") or "").strip() or username
    if not from_address:
        raise MailerError(
            "SMTP has no from address — set one under Config & Settings → Settings."
        )

    msg = EmailMessage()
    msg["From"] = from_address
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        # Port 465 is implicit TLS; anything else is plain SMTP with an
        # opportunistic STARTTLS upgrade when TLS is enabled.
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=_SEND_TIMEOUT_SECONDS) as smtp:
                if username and password:
                    smtp.login(username, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=_SEND_TIMEOUT_SECONDS) as smtp:
                if use_tls:
                    smtp.starttls()
                if username and password:
                    smtp.login(username, password)
                smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise MailerError(f"Could not send mail via {host}:{port}: {exc}") from exc

    logger.log(f"sent mail to {to}: {subject!r}")


async def send_mail(to: str, subject: str, body: str) -> None:
    await asyncio.to_thread(_send_sync, to, subject, body)
