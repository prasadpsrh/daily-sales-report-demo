"""Send email over SMTP.

Works with any provider that offers SMTP: Brevo, SendGrid, Amazon SES,
Mailgun, or a Google Workspace SMTP relay. Settings come from environment
variables (on Cloud Run, SMTP_PASSWORD is injected from Secret Manager):

    SMTP_HOST      e.g. smtp-relay.brevo.com
    SMTP_PORT      587 (STARTTLS, default) or 465 (SSL)
    SMTP_USER
    SMTP_PASSWORD
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

log = logging.getLogger(__name__)


def build_message(
    *,
    sender: str,
    to: list[str],
    subject: str,
    html: str,
    text: str,
    inline_images: dict[str, bytes] | None = None,
) -> EmailMessage:
    """Build a multipart email. `inline_images` maps a CID name to PNG bytes;
    reference them in the HTML as src="cid:<name>"."""
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1].rstrip(">") if "@" in sender else None)
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if inline_images:
        html_part = msg.get_payload()[1]
        for cid, data in inline_images.items():
            html_part.add_related(data, maintype="image", subtype="png", cid=f"<{cid}>",
                                  filename=f"{cid}.png", disposition="inline")
    return msg


def send(msg: EmailMessage) -> None:
    host = os.environ.get("SMTP_HOST")
    if not host:
        raise RuntimeError("SMTP_HOST is not set - cannot send email.")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")

    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=context, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls(context=context)
    try:
        if user and password:
            server.login(user, password)
        server.send_message(msg)
    finally:
        server.quit()
    log.info("Email sent to %s: %s", msg["To"], msg["Subject"])
