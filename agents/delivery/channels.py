"""Delivery channels: real-time push via the existing socket server, and email."""
from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, Optional

import requests


def push_socket(socket_url: str, recipient_id: str, payload: Dict[str, Any]) -> bool:
    """Push to the recipient's own room through the socket server's /emit.

    The socket server routes "agent:notification" to the room named after the
    employee ID (the same room every logged-in client joins on 'register').
    """
    if not socket_url:
        return False
    try:
        r = requests.post(f"{socket_url}/emit", json={
            "event": "agent:notification",
            "data": {"recipient_id": recipient_id, "notification": payload},
        }, timeout=3)
        return r.ok
    except Exception:
        return False


def send_email(settings, to_email: str, to_name: str, subject: str, html: str, text: str) -> Optional[str]:
    """Returns None on success, an error string otherwise."""
    if not to_email:
        return "no email address"
    if not settings.mail_from:
        return "AGENTS_MAIL_FROM / MAIL_USERNAME not configured"
    try:
        if settings.brevo_api_key:
            r = requests.post("https://api.brevo.com/v3/smtp/email", timeout=10, headers={
                "api-key": settings.brevo_api_key, "accept": "application/json", "content-type": "application/json"},
                json={"sender": {"email": settings.mail_from, "name": settings.mail_from_name},
                      "to": [{"email": to_email, "name": to_name or to_email}],
                      "subject": subject, "htmlContent": html, "textContent": text})
            return None if r.status_code < 300 else f"brevo {r.status_code}: {r.text[:200]}"
        if not settings.smtp_username:
            return "SMTP not configured"
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{settings.mail_from_name} <{settings.mail_from}>"
        msg["To"] = to_email
        msg.attach(MIMEText(text, "plain", "utf-8"))
        msg.attach(MIMEText(html, "html", "utf-8"))
        with smtplib.SMTP(settings.smtp_server, settings.smtp_port, timeout=10) as s:
            s.starttls()
            s.login(settings.smtp_username, settings.smtp_password)
            s.sendmail(settings.mail_from, [to_email], msg.as_string())
        return None
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
