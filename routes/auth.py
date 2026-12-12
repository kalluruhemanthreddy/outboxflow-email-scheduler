 from functools import wraps
from authlib.integrations.flask_client import OAuth
from flask import Blueprint, current_app, jsonify, redirect, render_template, session, url_for
from models import User, db

auth_bp = Blueprint("auth", __name__)
oauth = OAuth()


def init_oauth(app):
    oauth.init_app(app)
    if app.config.get("GOOGLE_CLIENT_ID") and app.config.get("GOOGLE_CLIENT_SECRET"):
        oauth.register(
            name="google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={
                "scope": "openid email profile https://www.googleapis.com/auth/gmail.send"
            },
        )


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        return fn(user, *args, **kwargs)

    return wrapper


@auth_bp.route("/login")
def login_page():
    if get_current_user():
        return redirect(url_for("dashboard"))
    google_configured = bool(
        current_app.config.get("GOOGLE_CLIENT_ID") and current_app.config.get("GOOGLE_CLIENT_SECRET")
    )
    return render_template(
        "login.html",
        google_configured=google_configured,
        enable_demo_login=current_app.config.get("ENABLE_DEMO_LOGIN", False),
    )


@auth_bp.route("/auth/google")
def auth_google():
    if not (current_app.config.get("GOOGLE_CLIENT_ID") and current_app.config.get("GOOGLE_CLIENT_SECRET")):
        return redirect(url_for("auth.login_page"))
    redirect_uri = url_for("auth.auth_google_callback", _external=True)
    return oauth.google.authorize_redirect(
        redirect_uri,
        access_type="offline",
        prompt="consent",
    )


@auth_bp.route("/auth/google/callback")
def auth_google_callback():
    token = oauth.google.authorize_access_token()
    user_info = token.get("userinfo")
    if not user_info:
        user_info = oauth.google.userinfo()

    google_id = str(user_info["sub"])
    email = user_info["email"].lower()
    name = user_info.get("name") or email.split("@")[0]
    avatar_url = user_info.get("picture")

    user = User.query.filter_by(google_id=google_id).first()
    if not user:
        user = User.query.filter_by(email=email).first()
    if not user:
        user = User(
            google_id=google_id,
            email=email,
            name=name,
            avatar_url=avatar_url,
            slack_webhook_url=current_app.config.get("DEFAULT_SLACK_WEBHOOK_URL") or None,
        )
        db.session.add(user)
    else:
        user.google_id = google_id
        user.name = name
        user.avatar_url = avatar_url

    if token.get("access_token"):
        user.google_access_token = token.get("access_token")
    if token.get("refresh_token"):
        user.google_refresh_token = token.get("refresh_token")

    db.session.commit()
    session["user_id"] = user.id
    return redirect(url_for("dashboard"))


@auth_bp.route("/auth/demo", methods=["POST", "GET"])
def auth_demo():
    if not current_app.config.get("ENABLE_DEMO_LOGIN", False):
        return jsonify({"error": "Demo login is disabled"}), 403

    user = User.query.filter_by(google_id="demo-google-user").first()
    if not user:
        user = User(
            google_id="demo-google-user",
            email="demo@outboxflow.app",
            name="Demo Workspace User",
            avatar_url="",
            slack_webhook_url=current_app.config.get("DEFAULT_SLACK_WEBHOOK_URL") or None,
        )
        db.session.add(user)
        db.session.commit()

    session["user_id"] = user.id
    return redirect(url_for("dashboard"))


@auth_bp.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    return redirect(url_for("auth.login_page"))


@auth_bp.route("/api/me")
@login_required
def api_me(user):
    from services.email_service import is_smtp_configured

    return jsonify(
        {
            "user": user.to_dict(),
            "system": {
                "smtp_configured": bool(
                    user.google_access_token or is_smtp_configured(current_app.config)
                ),
                "google_oauth_configured": bool(
                    current_app.config.get("GOOGLE_CLIENT_ID")
                    and current_app.config.get("GOOGLE_CLIENT_SECRET")
                ),
            },
        }
    )
