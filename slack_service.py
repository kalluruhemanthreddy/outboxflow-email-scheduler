from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
import requests
from flask import current_app
from models import SlackLog, User, db


def _build_blocks(title: str, fields: List[Dict[str, str]], footer: str) -> List[Dict]:
    field_blocks = [
        {"type": "mrkdwn", "text": f"*{item['label']}*\n{item['value']}"}
        for item in fields
    ]
    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": title[:150], "emoji": True},
        },
        {"type": "section", "fields": field_blocks[:10]},
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": footer}],
        },
    ]
    return blocks


def send_slack_notification(
    user: User,
    event_type: str,
    title: str,
    fields: List[Dict[str, str]],
    campaign_id: Optional[int] = None,
) -> Tuple[bool, str]:
    """
    Dispatch a rich Block Kit notification via Incoming Webhook or Bot Token API
    and record the attempt in SlackLog.
    """
    webhook_url = (user.slack_webhook_url or current_app.config.get("DEFAULT_SLACK_WEBHOOK_URL") or "").strip()
    bot_token = (user.slack_bot_token or current_app.config.get("DEFAULT_SLACK_BOT_TOKEN") or "").strip()
    channel = (user.slack_channel or current_app.config.get("DEFAULT_SLACK_CHANNEL") or "").strip()

    if not webhook_url and not (bot_token and channel):
        return False, "Slack is not configured."

    timestamp_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    footer = f"OutboxFlow • {event_type.replace('_', ' ').title()} • {timestamp_str}"
    blocks = _build_blocks(title, fields, footer)
    fallback_text = f"{title} — " + " | ".join(f"{f['label']}: {f['value']}" for f in fields)

    status_code = None
    success = False
    error_message = ""
    target_label = "Incoming Webhook" if webhook_url else f"Channel {channel}"

    try:
        if webhook_url:
            resp = requests.post(
                webhook_url,
                json={"text": fallback_text, "blocks": blocks},
                timeout=10,
            )
            status_code = resp.status_code
            if 200 <= resp.status_code < 300:
                success = True
            else:
                error_message = f"HTTP {resp.status_code}: {resp.text[:200]}"
        else:
            resp = requests.post(
                "https://slack.com/api/chat.postMessage",
                headers={
                    "Authorization": f"Bearer {bot_token}",
                    "Content-Type": "application/json; charset=utf-8",
                },
                json={"channel": channel, "text": fallback_text, "blocks": blocks},
                timeout=10,
            )
            status_code = resp.status_code
            data = resp.json() if resp.content else {}
            if resp.status_code == 200 and data.get("ok"):
                success = True
            else:
                error_message = data.get("error") or f"HTTP {resp.status_code}"
    except Exception as exc:
        error_message = str(exc)

    log_entry = SlackLog(
        user_id=user.id,
        campaign_id=campaign_id,
        event_type=event_type,
        target=target_label,
        message_summary=title[:500],
        status_code=status_code,
        success=success,
        error_message=error_message or None,
    )
    db.session.add(log_entry)
    db.session.commit()

    return success, error_message
