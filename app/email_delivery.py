import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

import httpx

from app.config import Settings

Purpose = Literal["verify_email", "reset_password"]


def delivery_configured(settings: Settings) -> bool:
    return bool(settings.recovery_webhook_url or (settings.smtp_host and settings.smtp_sender))


def send_identity_code(settings: Settings, purpose: Purpose, recipient: str, code: str) -> None:
    if settings.recovery_webhook_url:
        payload = {"email": recipient, "token": code}
        if purpose == "verify_email":
            payload["purpose"] = purpose
        kwargs = {}
        if settings.identity_webhook_token:
            kwargs["headers"] = {
                "Authorization": f"Bearer {settings.identity_webhook_token.get_secret_value()}"
            }
        httpx.post(
            settings.recovery_webhook_url.get_secret_value(), json=payload, timeout=5, **kwargs
        ).raise_for_status()
        return

    context = ssl.create_default_context(cafile=settings.smtp_ca_file)
    message = EmailMessage()
    message["From"] = settings.smtp_sender
    message["To"] = recipient
    message["Subject"] = "Verify your email" if purpose == "verify_email" else "Reset your password"
    message.set_content(f"{message['Subject']} using this one-time code:\n\n{code}\n\n"
                        "It expires in 20 minutes. If you did not request it, ignore this email.")
    if settings.smtp_security == "implicit":
        transport = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=5, context=context)
    else:
        transport = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5)
    with transport:
        if settings.smtp_security == "starttls":
            transport.starttls(context=context)
        if settings.smtp_username and settings.smtp_password:
            transport.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        transport.send_message(message, from_addr=settings.smtp_sender, to_addrs=[recipient])
