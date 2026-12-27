"""Sends the digest over SMTP. Works with Gmail using an app password.
(Adapted from job-search-linguist.)

Environment: SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD,
EMAIL_TO (comma-separated)."""

import os
import smtplib
from email.message import EmailMessage


def send(subject: str, text: str, html: str) -> None:
    user = os.environ["SMTP_USER"]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = os.environ["EMAIL_TO"]
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT") or 587), timeout=60) as smtp:
        smtp.starttls()
        smtp.login(user, os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
