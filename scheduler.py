 from datetime import timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from models import Campaign, ScheduledEmail, User, db, utcnow
from services.email_service import send_email
from services.slack_service import send_slack_notification

_scheduler = None


def process_due_emails(app):
    """Background worker that processes due scheduled emails with rate-limiting and Slack alerts."""
    with app.app_context():
        now = utcnow()
        one_hour_ago = now - timedelta(hours=1)

        due_emails = (
            ScheduledEmail.query.join(Campaign)
            .filter(
                ScheduledEmail.status == "scheduled",
                ScheduledEmail.scheduled_for <= now,
                Campaign.status.in_(["scheduled", "running"]),
            )
            .order_by(ScheduledEmail.scheduled_for.asc())
            .limit(25)
            .all()
        )

        touched_campaign_ids = set()

        for email_job in due_emails:
            campaign = email_job.campaign
            if campaign.status not in ("scheduled", "running"):
                continue

            # Enforce per-campaign hourly rate limit
            sent_last_hour = ScheduledEmail.query.filter(
                ScheduledEmail.campaign_id == campaign.id,
                ScheduledEmail.status == "sent",
                ScheduledEmail.sent_at >= one_hour_ago,
            ).count()
            if sent_last_hour >= campaign.hourly_limit:
                continue

            if campaign.status == "scheduled":
                campaign.status = "running"

            email_job.status = "sending"
            db.session.commit()

            campaign_user = db.session.get(User, campaign.user_id)
            ok, mode, err = send_email(
                to_email=email_job.recipient_email,
                subject=email_job.rendered_subject,
                body_text=email_job.rendered_body,
                sender_name=campaign.sender_name,
                config=app.config,
                user=campaign_user,
            )

            email_job.delivery_mode = mode
            if ok:
                email_job.status = "sent"
                email_job.sent_at = utcnow()
                email_job.error_message = None
                campaign.sent_count += 1
            else:
                email_job.status = "failed"
                email_job.error_message = err[:500]
                campaign.failed_count += 1

            db.session.commit()
            touched_campaign_ids.add(campaign.id)

        # Check if any touched campaigns have finished all scheduled emails
        for cid in touched_campaign_ids:
            campaign = db.session.get(Campaign, cid)
            if not campaign or campaign.status not in ("scheduled", "running"):
                continue

            remaining = ScheduledEmail.query.filter(
                ScheduledEmail.campaign_id == campaign.id,
                ScheduledEmail.status.in_(["scheduled", "sending"]),
            ).count()

            if remaining == 0:
                campaign.completed_at = utcnow()
                campaign.status = "failed" if (campaign.sent_count == 0 and campaign.failed_count > 0) else "completed"
                db.session.commit()

                user = db.session.get(User, campaign.user_id)
                if user:
                    if campaign.status == "completed" and user.slack_notify_completed:
                        send_slack_notification(
                            user=user,
                            event_type="campaign_completed",
                            title=f"Campaign Completed: {campaign.name}",
                            fields=[
                                {"label": "Subject", "value": campaign.subject},
                                {"label": "Sent", "value": f"{campaign.sent_count} / {campaign.total_recipients}"},
                                {"label": "Failed", "value": str(campaign.failed_count)},
                                {"label": "Status", "value": campaign.status.upper()},
                            ],
                            campaign_id=campaign.id,
                        )
                    elif campaign.status == "failed" and user.slack_notify_failed:
                        send_slack_notification(
                            user=user,
                            event_type="campaign_failed",
                            title=f"Campaign Failed: {campaign.name}",
                            fields=[
                                {"label": "Subject", "value": campaign.subject},
                                {"label": "Failed Count", "value": str(campaign.failed_count)},
                                {"label": "Action", "value": "Inspect error logs & retry failed emails"},
                            ],
                            campaign_id=campaign.id,
                        )


def start_scheduler(app):
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    interval = int(app.config.get("SCHEDULER_INTERVAL_SECONDS", 5))
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        func=process_due_emails,
        args=[app],
        trigger="interval",
        seconds=interval,
        id="outboxflow_email_worker",
        replace_existing=True,
        max_instances=1,
    )
    _scheduler.start()
    return _scheduler
