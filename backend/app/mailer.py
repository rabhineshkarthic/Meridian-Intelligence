"""Outgoing email for sign-in codes (friends mode with MERIDIAN_EMAIL_OTP). Standard library only.

The provider is any authenticated SMTP service configured in backend/.env (for example Gmail with an app password).
The connection is always encrypted (STARTTLS or SSL); plain SMTP is accepted only for a test server on this machine.
Nothing here logs the code, the recipient's code email or the SMTP password.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app import config

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class MailError(Exception):
    """The code could not be handed to the mail provider. Sign-in fails closed: no session is created."""


def configured() -> bool:
    s = config.settings
    return bool(s.smtp_host and s.mail_from and (s.smtp_security == "none" or (s.smtp_user and s.smtp_password)))


def _message(to: str, name: str, code: str) -> EmailMessage:
    s = config.settings
    greeting = f"Hello {name.split()[0]}," if name.strip() else "Hello,"
    msg = EmailMessage()
    msg["Subject"] = "Your Meridian Intelligence sign-in code"
    msg["From"] = formataddr((s.mail_from_name, s.mail_from))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=s.mail_from.split("@")[-1])
    msg["Auto-Submitted"] = "auto-generated"
    text = (
        f"{greeting}\n\n"
        f"Your Meridian Intelligence sign-in code is:\n\n    {code}\n\n"
        "It expires in 10 minutes and can be used once.\n\n"
        "If you did not just open your Meridian link, you can ignore this email: nobody can sign in without this code.\n"
        "Never share this code with anyone.\n"
    )
    msg.set_content(text)
    msg.add_alternative(
        f"""<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;color:#111827;max-width:440px">
<p>{greeting}</p>
<p>Your Meridian Intelligence sign-in code is:</p>
<p style="font-size:28px;font-weight:600;letter-spacing:6px;margin:16px 0;color:#0B1528">{code}</p>
<p style="color:#4B5563">It expires in 10 minutes and can be used once.</p>
<p style="color:#6B7280;font-size:13px">If you did not just open your Meridian link, you can ignore this email: nobody can sign in
without this code. Never share this code with anyone.</p>
</div>""",
        subtype="html",
    )
    return msg


def send_sign_in_code(to: str, name: str, code: str) -> None:
    """Hands the message to the provider, or raises MailError. Never retries silently and never logs the code."""
    s = config.settings
    if not configured():
        raise MailError("Email sending is not configured.")
    if s.smtp_security == "none" and s.smtp_host not in LOCAL_HOSTS:
        raise MailError("Unencrypted SMTP is only allowed for a test server on this machine.")
    msg = _message(to, name, code)
    context = ssl.create_default_context()
    try:
        if s.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
        with server:
            if s.smtp_security == "starttls":
                server.starttls(context=context)
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            refused = server.send_message(msg)
            if refused:
                raise MailError("The mail provider refused the recipient.")
    except MailError:
        raise
    except (smtplib.SMTPException, OSError, ssl.SSLError) as e:
        # Only the error type is kept: provider messages can echo addresses or credentials.
        raise MailError(f"The mail provider could not be reached or refused the message ({type(e).__name__}).") from e
