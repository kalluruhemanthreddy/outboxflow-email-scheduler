from datetime import datetime, timedelta, timezone
from flask import Blueprint, Response, current_app, jsonify, request
from models import Campaign, ScheduledEmail, SlackLog, db, utcnow
from routes.auth import login_required
from services.email_service import (
    parse_recipients_from_csv,
    parse_recipients_from_text,
    render_template_vars,
)
from services.slack_service import send_slack_notification

campaigns_bp = Blueprint("campaigns", __name__)


def _parse_iso_to_utc_naive(dt_str: str) -> datetime:
    if not dt_str:
        return utcnow()
    cleaned = dt_str.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is not None:
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


@campaigns_bp.route("/api/stats")
@login_required
def get_stats(user):
    campaigns = Campaign.query.filter_by(user_id=user.id).all()
    campaign_ids = [c.id for c in campaigns]

    total_campaigns = len(campaigns)
    if campaign_ids:
        scheduled_count = ScheduledEmail.query.filter(
            ScheduledEmail.campaign_id.in_(campaign_ids),
            ScheduledEmail.status == "scheduled",
        ).count()
        sent_count = ScheduledEmail.query.filter(
            ScheduledEmail.campaign_id.in_(campaign_ids),
            ScheduledEmail.status == "sent",
        ).count()
        failed_count = ScheduledEmail.query.filter(
            ScheduledEmail.campaign_id.in_(campaign_ids),
            ScheduledEmail.status == "failed",
        ).count()
    else:
        scheduled_count = sent_count = failed_count = 0

    attempted = sent_count + failed_count
    delivery_rate = round((sent_count / attempted) * 100, 1) if attempted > 0 else 100.0
    slack_alerts_sent = SlackLog.query.filter_by(user_id=user.id, success=True).count()

    return jsonify(
        {
            "total_campaigns": total_campaigns,
            "scheduled_emails": scheduled_count,
            "sent_emails": sent_count,
            "failed_emails": failed_count,
            "delivery_rate": delivery_rate,
            "slack_alerts_sent": slack_alerts_sent,
        }
    )


@campaigns_bp.route("/api/campaigns", methods=["GET"])
@login_required
def list_campaigns(user):
    campaigns = (
        Campaign.query.filter_by(user_id=user.id)
        .order_by(Campaign.created_at.desc())
        .all()
    )
    return jsonify({"campaigns": [c.to_dict() for c in campaigns]})


@campaigns_bp.route("/api/campaigns", methods=["POST"])
@login_required
def create_campaign(user):
    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.form
        csv_file = request.files.get("csv_file")
    else:
        data = request.get_json(silent=True) or {}
        csv_file = None

    name = (data.get("name") or "").strip()
    subject = (data.get("subject") or "").strip()
    body = (data.get("body") or "").strip()
    sender_name = (data.get("sender_name") or user.name or current_app.config.get("DEFAULT_FROM_NAME", "OutboxFlow")).strip()
    send_now = str(data.get("send_now", "false")).lower() in ("1", "true", "yes")
    delay_seconds = max(0, min(3600, int(data.get("delay_seconds") or 5)))
    hourly_limit = max(1, min(10000, int(data.get("hourly_limit") or 100)))

    if not name or not subject or not body:
        return jsonify({"error": "Campaign name, subject, and body are required."}), 400

    recipients = []
    invalid_emails = []

    if csv_file and csv_file.filename:
        r_csv, inv_csv = parse_recipients_from_csv(csv_file.read())
        recipients.extend(r_csv)
        invalid_emails.extend(inv_csv)

    raw_text = (data.get("recipients_text") or "").strip()
    if raw_text:
        r_txt, inv_txt = parse_recipients_from_text(raw_text)
        existing = {r["email"] for r in recipients}
        for r in r_txt:
            if r["email"] not in existing:
                recipients.append(r)
                existing.add(r["email"])
        invalid_emails.extend(inv_txt)

    if not recipients:
        return jsonify(
            {
                "error": "No valid recipient email addresses found.",
                "invalid_emails": invalid_emails,
            }
        ), 400

    if send_now:
        start_time = utcnow()
    else:
        scheduled_at_str = (data.get("scheduled_at") or "").strip()
        try:
            start_time = _parse_iso_to_utc_naive(scheduled_at_str)
        except ValueError:
            return jsonify({"error": "Invalid scheduled_at datetime format."}), 400

    campaign = Campaign(
        user_id=user.id,
        name=name,
        subject=subject,
        body=body,
        sender_name=sender_name,
        scheduled_at=start_time,
        delay_seconds=delay_seconds,
        hourly_limit=hourly_limit,
        status="scheduled",
        total_recipients=len(recipients),
    )
    db.session.add(campaign)
    db.session.flush()

    for idx, r in enumerate(recipients):
        email_time = start_time + timedelta(seconds=idx * delay_seconds)
        job = ScheduledEmail(
            campaign_id=campaign.id,
            recipient_email=r["email"],
            recipient_name=r.get("name", ""),
            recipient_company=r.get("company", ""),
            rendered_subject=render_template_vars(subject, r.get("name", ""), r.get("company", ""), r["email"]),
            rendered_body=render_template_vars(body, r.get("name", ""), r.get("company", ""), r["email"]),
            scheduled_for=email_time,
            status="scheduled",
        )
        db.session.add(job)

    db.session.commit()

    if user.slack_notify_scheduled:
        send_slack_notification(
            user=user,
            event_type="campaign_scheduled",
            title=f"New Bulk Campaign Scheduled: {campaign.name}",
            fields=[
                {"label": "Subject", "value": campaign.subject},
                {"label": "Recipients", "value": str(campaign.total_recipients)},
                {"label": "Start Time (UTC)", "value": start_time.strftime("%Y-%m-%d %H:%M:%S")},
                {"label": "Throttle", "value": f"{delay_seconds}s delay • {hourly_limit}/hr max"},
            ],
            campaign_id=campaign.id,
        )

    return jsonify(
        {
            "campaign": campaign.to_dict(),
            "scheduled_count": len(recipients),
            "invalid_emails": invalid_emails,
        }
    ), 201


@campaigns_bp.route("/api/emails", methods=["GET"])
@login_required
def list_emails(user):
    status_filter = (request.args.get("status") or "all").strip().lower()
    campaign_id = request.args.get("campaign_id", type=int)

    query = (
        ScheduledEmail.query.join(Campaign)
        .filter(Campaign.user_id == user.id)
    )
    if campaign_id:
        query = query.filter(ScheduledEmail.campaign_id == campaign_id)
    if status_filter != "all":
        query = query.filter(ScheduledEmail.status == status_filter)

    emails = query.order_by(ScheduledEmail.scheduled_for.desc()).limit(250).all()
    return jsonify({"emails": [e.to_dict() for e in emails]})


@campaigns_bp.route("/api/campaigns/<int:campaign_id>/pause", methods=["POST"])
@login_required
def pause_campaign(user, campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=user.id).first_or_404()
    if campaign.status in ("scheduled", "running"):
        campaign.status = "paused"
        db.session.commit()
    return jsonify({"campaign": campaign.to_dict()})


@campaigns_bp.route("/api/campaigns/<int:campaign_id>/resume", methods=["POST"])
@login_required
def resume_campaign(user, campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=user.id).first_or_404()
    if campaign.status == "paused":
        campaign.status = "scheduled"
        db.session.commit()
    return jsonify({"campaign": campaign.to_dict()})


@campaigns_bp.route("/api/campaigns/<int:campaign_id>/cancel", methods=["POST"])
@login_required
def cancel_campaign(user, campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=user.id).first_or_404()
    campaign.status = "cancelled"
    ScheduledEmail.query.filter_by(campaign_id=campaign.id, status="scheduled").update(
        {"status": "cancelled"}
    )
    db.session.commit()
    return jsonify({"campaign": campaign.to_dict()})


@campaigns_bp.route("/api/campaigns/<int:campaign_id>/retry-failed", methods=["POST"])
@login_required
def retry_failed(user, campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=user.id).first_or_404()
    failed_jobs = ScheduledEmail.query.filter_by(campaign_id=campaign.id, status="failed").all()
    if not failed_jobs:
        return jsonify({"message": "No failed emails to retry.", "retried": 0})

    now = utcnow()
    for idx, job in enumerate(failed_jobs):
        job.status = "scheduled"
        job.error_message = None
        job.scheduled_for = now + timedelta(seconds=idx * campaign.delay_seconds)

    campaign.failed_count = 0
    campaign.status = "scheduled"
    campaign.completed_at = None
    db.session.commit()
    return jsonify({"campaign": campaign.to_dict(), "retried": len(failed_jobs)})


@campaigns_bp.route("/api/campaigns/<int:campaign_id>", methods=["DELETE"])
@login_required
def delete_campaign(user, campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=user.id).first_or_404()
    db.session.delete(campaign)
    db.session.commit()
    return jsonify({"deleted": True, "id": campaign_id})


@campaigns_bp.route("/api/sample-csv", methods=["GET"])
def download_sample_csv():
    csv_data = (
        "email,name,company\n"
        "alex.rivera@example.com,Alex Rivera,Acme Labs\n"
        "priya.nair@example.com,Priya Nair,CloudScale AI\n"
        "marcus.chen@example.com,Marcus Chen,Velocity Growth\n"
    )
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=sample_recipients.csv"},
    )
