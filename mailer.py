"""Sends email through any SMTP provider. The settings are described in .env.example."""
import os
import smtplib
import ssl
from email.message import EmailMessage


def is_configured():
    return all(os.getenv(name) for name in ("SMTP_HOST", "MAIL_FROM", "APP_URL"))


def send_reset_email(to, token):
    # APP_URL comes from our settings: a link built from the request could be
    # pointed at an attacker's site by faking the Host header.
    link = f"{os.environ['APP_URL'].rstrip('/')}/reset/{token}"
    msg = EmailMessage()
    msg["Subject"] = "Reset your AI Career Copilot password"
    msg["From"] = os.environ["MAIL_FROM"]
    msg["To"] = to
    msg.set_content(
        "Someone asked to reset the password for this account.\n\n"
        f"Choose a new password here (the link works once, for 30 minutes):\n{link}\n\n"
        "If this wasn't you, ignore this email. Your password has not changed.\n"
    )
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT") or 587), timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
        smtp.send_message(msg)
