from flask import Blueprint, jsonify, request
from models import SlackLog, db
from routes.auth import login_required
from services.slack_service import send_slack_notification

slack_bp = Blueprint("slack", __name__)


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 12:
        return "••••••"
    return value[:8] + "••••••••" + value[-4:]


@slack_bp.route("/api/slack/config", methods=["GET"])
@login_required
def get_slack_config(user):
    return jsonify(
        {
            "connected": bool(user.slack_webhook_url or (user.slack_bot_token and user.slack_channel)),
            "webhook_configured": bool(user.slack_webhook_url),
            "webhook_masked": _mask_secret(user.slack_webhook_url or ""),
            "bot_configured": bool(user.slack_bot_token and user.slack_channel),
            "slack_channel": user.slack_channel or "",
            "notify_scheduled": user.slack_notify_scheduled,
            "notify_completed": user.slack_notify_completed,
            "notify_failed": user.slack_notify_failed,
        }
    )


@slack_bp.route("/api/slack/config", methods=["POST"])
@login_required
def save_slack_config(user):
    data = request.get_json(silent=True) or {}

    if "slack_webhook_url" in data:
        webhook = (data.get("slack_webhook_url") or "").strip()
        if webhook and not webhook.startswith("https://hooks.slack.com/"):
            return jsonify({"error": "Slack Webhook URL must start with https://hooks.slack.com/"}), 400
        user.slack_webhook_url = webhook or None

    if "slack_bot_token" in data:
        token = (data.get("slack_bot_token") or "").strip()
        if token:
            user.slack_bot_token = token
        elif data.get("clear_bot_token"):
            user.slack_bot_token = None

    if "slack_channel" in data:
        user.slack_channel = (data.get("slack_channel") or "").strip() or None

    if "notify_scheduled" in data:
        user.slack_notify_scheduled = bool(data["notify_scheduled"])
    if "notify_completed" in data:
        user.slack_notify_completed = bool(data["notify_completed"])
    if "notify_failed" in data:
        user.slack_notify_failed = bool(data["notify_failed"])

    db.session.commit()
    return jsonify({"saved": True, "connected": bool(user.slack_webhook_url or (user.slack_bot_token and user.slack_channel))})


@slack_bp.route("/api/slack/test", methods=["POST"])
@login_required
def test_slack(user):
    ok, err = send_slack_notification(
        user=user,
        event_type="connection_test",
        title="OutboxFlow Connected to Slack",
        fields=[
            {"label": "Workspace User", "value": f"{user.name} ({user.email})"},
            {"label": "Status", "value": "Webhook / Bot integration verified"},
        ],
    )
    if ok:
        return jsonify({"ok": True, "message": "Test notification sent to Slack!"})
    return jsonify({"ok": False, "error": err or "Failed to send Slack notification."}), 400


@slack_bp.route("/api/slack/logs", methods=["GET"])
@login_required
def get_slack_logs(user):
    logs = (
        SlackLog.query.filter_by(user_id=user.id)
        .order_by(SlackLog.created_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({"logs": [l.to_dict() for l in logs]})
