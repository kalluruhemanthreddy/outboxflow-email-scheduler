 import base64
import csv
import io
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Dict, List, Optional, Tuple
import requests

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_email(address: str) -> bool:
    return bool(address and EMAIL_REGEX.match(address.strip()))


def render_template_vars(text: str, name: str = "", company: str = "", email: str = "") -> str:
    replacements = {
        "{{name}}": name or "there",
        "{{company}}": company or "your team",
        "{{email}}": email or "",
    }
    rendered = text
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)
    return rendered


def parse_recipients_from_csv(raw_bytes: bytes) -> Tuple[List[Dict[str, str]], List[str]]:
    """Parse recipients from uploaded CSV bytes. Supports email, name, company columns."""
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    recipients: List[Dict[str, str]] = []
    invalid: List[str] = []
    seen = set()

    if not reader.fieldnames:
        return parse_recipients_from_text(text)

    normalized_fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    email_col = (
        normalized_fields.get("email")
        or normalized_fields.get("email_address")
        or normalized_fields.get("recipient")
    )
    name_col = normalized_fields.get("name") or normalized_fields.get("first_name")
    company_col = normalized_fields.get("company") or normalized_fields.get("organization")

    if not email_col:
        return parse_recipients_from_text(text)

    for row in reader:
        raw_email = (row.get(email_col) or "").strip()
        if not raw_email:
            continue
        lower_email = raw_email.lower()
        if not is_valid_email(lower_email):
            invalid.append(raw_email)
            continue
        if lower_email in seen:
            continue
        seen.add(lower_email)
        recipients.append(
            {
                "email": lower_email,
                "name": (row.get(name_col) or "").strip() if name_col else "",
                "company": (row.get(company_col) or "").strip() if company_col else "",
            }
        )
    return recipients, invalid


def parse_recipients_from_text(raw_text: str) -> Tuple[List[Dict[str, str]], List[str]]:
    """Parse recipients from newline/comma separated text (email or email,name,company)."""
    recipients: List[Dict[str, str]] = []
    invalid: List[str] = []
    seen = set()

    for line in raw_text.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("email"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) > 1 and all(is_valid_email(p) for p in parts if p):
            for p in parts:
                if not p:
                    continue
                lower_email = p.lower()
                if lower_email not in seen:
                    seen.add(lower_email)
                    recipients.append({"email": lower_email, "name": "", "company": ""})
            continue

        raw_email = parts[0]
        lower_email = raw_email.lower()
        if not is_valid_email(lower_email):
            invalid.append(raw_email)
            continue
        if lower_email in seen:
            continue
        seen.add(lower_email)
        recipients.append(
            {
                "email": lower_email,
                "name": parts[1] if len(parts) > 1 else "",
                "company": parts[2] if len(parts) > 2 else "",
            }
        )
    return recipients, invalid


def is_smtp_configured(config) -> bool:
    return bool(config.get("SMTP_HOST") and config.get("SMTP_USER") and config.get("SMTP_PASS"))


def _build_mime_message(to_email: str, subject: str, body_text: str, sender_name: str, sender_email: str) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((sender_name or "OutboxFlow", sender_email))
    msg["To"] = to_email

    html_body = body_text.replace("\n", "<br>")
    msg.attach(MIMEText(body_text, "plain", "utf-8"))
    msg.attach(
        MIMEText(
            f"<div style='font-family:Inter,Arial,sans-serif;font-size:15px;line-height:1.6;color:#111827;'>{html_body}</div>",
            "html",
            "utf-8",
        )
    )
    return msg


def _refresh_google_access_token(user, config) -> Optional[str]:
    if not (user and user.google_refresh_token and config.get("GOOGLE_CLIENT_ID") and config.get("GOOGLE_CLIENT_SECRET")):
        return None
    try:
        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": config["GOOGLE_CLIENT_ID"],
                "client_secret": config["GOOGLE_CLIENT_SECRET"],
                "refresh_token": user.google_refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=10,
        )
        if resp.status_code == 200:
            new_token = resp.json().get("access_token")
            if new_token:
                from models import db
                user.google_access_token = new_token
                db.session.commit()
                return new_token
    except Exception:
        return None
    return None


def _send_via_gmail_api(to_email: str, subject: str, body_text: str, sender_name: str, user, config) -> Tuple[bool, str, str]:
    msg = _build_mime_message(to_email, subject, body_text, sender_name, user.email)
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    token = user.google_access_token
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

    for attempt in range(2):
        try:
            resp = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json={"raw": raw_b64},
                timeout=15,
            )
            if 200 <= resp.status_code < 300:
                return True, "gmail_api", ""
            if resp.status_code == 401 and attempt == 0:
                refreshed = _refresh_google_access_token(user, config)
                if refreshed:
                    token = refreshed
                    continue
            return False, "gmail_api", f"Gmail API HTTP {resp.status_code}: {resp.text[:300]}"
        except Exception as exc:
            return False, "gmail_api", str(exc)

    return False, "gmail_api", "Gmail API authorization failed."


def send_email(
    to_email: str,
    subject: str,
    body_text: str,
    sender_name: str,
    config,
    user=None,
) -> Tuple[bool, str, str]:
    """
    Send an email via Gmail REST API over HTTPS (works on Render free tier!)
    if the user signed in with Google; otherwise fall back to SMTP or dry-run.
    """
    if user and getattr(user, "google_access_token", None):
        return _send_via_gmail_api(to_email, subject, body_text, sender_name, user, config)

    if not is_smtp_configured(config):
        return True, "dry_run", ""

    smtp_host = config["SMTP_HOST"]
    smtp_port = int(config.get("SMTP_PORT", 587))
    smtp_user = config["SMTP_USER"]
    smtp_pass = config["SMTP_PASS"]
    use_tls = bool(config.get("SMTP_USE_TLS", True))

    msg = _build_mime_message(to_email, subject, body_text, sender_name, smtp_user)

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, [to_email], msg.as_string())
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, [to_email], msg.as_string())
        return True, "smtp", ""
    except Exception as exc:
        return False, "smtp", str(exc)
