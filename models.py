from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(128), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    avatar_url = db.Column(db.String(512), nullable=True)
    google_access_token = db.Column(db.Text, nullable=True)
    google_refresh_token = db.Column(db.Text, nullable=True)

    # Slack settings
    slack_webhook_url = db.Column(db.String(512), nullable=True)
    slack_bot_token = db.Column(db.String(255), nullable=True)
    slack_channel = db.Column(db.String(128), nullable=True)
    slack_notify_scheduled = db.Column(db.Boolean, default=True, nullable=False)
    slack_notify_completed = db.Column(db.Boolean, default=True, nullable=False)
    slack_notify_failed = db.Column(db.Boolean, default=True, nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    campaigns = db.relationship("Campaign", backref="user", lazy=True, cascade="all, delete-orphan")
    slack_logs = db.relationship("SlackLog", backref="user", lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "email": self.email,
            "name": self.name,
            "avatar_url": self.avatar_url,
            "slack_connected": bool(self.slack_webhook_url or (self.slack_bot_token and self.slack_channel)),
            "created_at": self.created_at.isoformat() + "Z",
        }


class Campaign(db.Model):
    __tablename__ = "campaigns"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(512), nullable=False)
    body = db.Column(db.Text, nullable=False)
    sender_name = db.Column(db.String(255), nullable=False, default="OutboxFlow")

    scheduled_at = db.Column(db.DateTime, nullable=False, index=True)
    delay_seconds = db.Column(db.Integer, default=5, nullable=False)
    hourly_limit = db.Column(db.Integer, default=100, nullable=False)

    # scheduled | running | paused | completed | cancelled | failed
    status = db.Column(db.String(32), default="scheduled", nullable=False, index=True)
    total_recipients = db.Column(db.Integer, default=0, nullable=False)
    sent_count = db.Column(db.Integer, default=0, nullable=False)
    failed_count = db.Column(db.Integer, default=0, nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

    emails = db.relationship(
        "ScheduledEmail", backref="campaign", lazy=True, cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "subject": self.subject,
            "body": self.body,
            "sender_name": self.sender_name,
            "scheduled_at": self.scheduled_at.isoformat() + "Z",
            "delay_seconds": self.delay_seconds,
            "hourly_limit": self.hourly_limit,
            "status": self.status,
            "total_recipients": self.total_recipients,
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
            "created_at": self.created_at.isoformat() + "Z",
            "completed_at": (self.completed_at.isoformat() + "Z") if self.completed_at else None,
        }


class ScheduledEmail(db.Model):
    __tablename__ = "scheduled_emails"

    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id"), nullable=False, index=True)
    recipient_email = db.Column(db.String(255), nullable=False, index=True)
    recipient_name = db.Column(db.String(255), nullable=True)
    recipient_company = db.Column(db.String(255), nullable=True)

    rendered_subject = db.Column(db.String(512), nullable=False)
    rendered_body = db.Column(db.Text, nullable=False)

    scheduled_for = db.Column(db.DateTime, nullable=False, index=True)
    sent_at = db.Column(db.DateTime, nullable=True)

    # scheduled | sending | sent | failed | cancelled
    status = db.Column(db.String(32), default="scheduled", nullable=False, index=True)
    error_message = db.Column(db.Text, nullable=True)
    delivery_mode = db.Column(db.String(32), default="gmail_api", nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "campaign_id": self.campaign_id,
            "campaign_name": self.campaign.name if self.campaign else "",
            "recipient_email": self.recipient_email,
            "recipient_name": self.recipient_name or "",
            "recipient_company": self.recipient_company or "",
            "rendered_subject": self.rendered_subject,
            "scheduled_for": self.scheduled_for.isoformat() + "Z",
            "sent_at": (self.sent_at.isoformat() + "Z") if self.sent_at else None,
            "status": self.status,
            "error_message": self.error_message,
            "delivery_mode": self.delivery_mode,
        }


class SlackLog(db.Model):
    __tablename__ = "slack_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    campaign_id = db.Column(db.Integer, nullable=True)
    event_type = db.Column(db.String(64), nullable=False)
    target = db.Column(db.String(255), nullable=False)
    message_summary = db.Column(db.String(512), nullable=False)
    status_code = db.Column(db.Integer, nullable=True)
    success = db.Column(db.Boolean, default=False, nullable=False)
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "campaign_id": self.campaign_id,
            "event_type": self.event_type,
            "target": self.target,
            "message_summary": self.message_summary,
            "status_code": self.status_code,
            "success": self.success,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() + "Z",
        }
        
