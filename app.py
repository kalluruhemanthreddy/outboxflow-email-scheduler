import os
from flask import Flask, jsonify, redirect, render_template, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from models import db
from routes.auth import auth_bp, get_current_user, init_oauth
from routes.campaigns import campaigns_bp
from routes.slack import slack_bp
from scheduler import start_scheduler


def create_app(config_override=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_override:
        app.config.update(config_override)

    # Support HTTPS reverse proxies (Render, Railway, Fly.io, Nginx)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

    db.init_app(app)
    init_oauth(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(campaigns_bp)
    app.register_blueprint(slack_bp)

    @app.route("/")
    def dashboard():
        user = get_current_user()
        if not user:
            return redirect(url_for("auth.login_page"))
        return render_template("dashboard.html", user=user)

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "service": "outboxflow"})

    with app.app_context():
        db.create_all()

    # Avoid starting two schedulers when Flask debug reloader is active
    if not app.config.get("TESTING"):
        if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
            start_scheduler(app)

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
