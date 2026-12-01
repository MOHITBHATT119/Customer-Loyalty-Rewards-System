"""Application factory and setup commands."""

from datetime import datetime, timedelta, timezone
import secrets

import click
from dotenv import load_dotenv

load_dotenv()

from flask import Flask, abort, render_template, request, session

from config import Config, TestConfig
from db import balance_for, close_db, get_db, init_db, query_one
from security import code_hint, generate_box_code, hash_code
from werkzeug.security import generate_password_hash


def create_app(test_config=None):
    app = Flask(__name__)
    if test_config and test_config.get("TESTING"):
        app.config.from_object(TestConfig)
    else:
        app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    from admin import bp as admin_bp
    from auth import bp as auth_bp
    from customer import bp as customer_bp
    from main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(admin_bp)

    app.teardown_appcontext(close_db)

    with app.app_context():
        init_db()
        _ensure_admin(app)

    @app.before_request
    def _verify_csrf():
        if not app.config.get("WTF_CSRF_ENABLED", True):
            return
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            token = session.get("_csrf_token")
            submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not token or not submitted or not secrets.compare_digest(token, submitted):
                abort(403)

    @app.context_processor
    def _inject_template_globals():
        from auth import current_user

        def csrf_token():
            if "_csrf_token" not in session:
                session["_csrf_token"] = secrets.token_hex(24)
            return session["_csrf_token"]

        user = current_user()
        nav_balance = balance_for(user["id"]) if user and user["role"] == "customer" else None
        return {
            "csrf_token": csrf_token,
            "nav_user": user,
            "nav_balance": nav_balance,
        }

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    return app


def _ensure_admin(app):
    """Create the factory-owner account on first run."""
    db = get_db()
    if query_one("SELECT id FROM users WHERE role = 'admin'") is not None:
        return
    db.execute(
        "INSERT INTO users (username, email, password_hash, role) "
        "VALUES (?, ?, ?, 'admin')",
        (
            app.config["ADMIN_USERNAME"],
            "owner@factory.example",
            generate_password_hash(app.config["ADMIN_PASSWORD"]),
        ),
    )
    db.commit()


def _seed_demo_data():
    db = get_db()
    if query_one("SELECT id FROM batches WHERE name = 'Launch batch 2026'"):
        click.echo("Demo data already exists; nothing to do.")
        return

    for username, email in (
        ("alice", "alice@example.com"),
        ("bob", "bob@example.com"),
    ):
        db.execute(
            "INSERT OR IGNORE INTO users (username, email, password_hash) "
            "VALUES (?, ?, ?)",
            (username, email, generate_password_hash("demo1234")),
        )

    expires = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
    cursor = db.execute(
        "INSERT INTO batches (name, quantity, expires_at, created_by) "
        "VALUES ('Launch batch 2026', 12, ?, "
        "(SELECT id FROM users WHERE role = 'admin' LIMIT 1))",
        (expires,),
    )
    batch_id = cursor.lastrowid
    codes = []
    for _ in range(12):
        code = generate_box_code()
        db.execute(
            "INSERT INTO codes (batch_id, code_hash, code_hint, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (batch_id, hash_code(code), code_hint(code), expires),
        )
        codes.append(code)

    for name, description, cost, stock in (
        ("Free box of product", "A replacement box, on us.", 100, 5),
        ("Branded factory mug", "Limited edition ceramic mug.", 50, 10),
        ("10% discount coupon", "Valid on your next order.", 30, 20),
    ):
        db.execute(
            "INSERT INTO rewards (name, description, point_cost, stock) "
            "VALUES (?, ?, ?, ?)",
            (name, description, cost, stock),
        )
    db.commit()

    click.echo("Demo users: alice / bob (password: demo1234)")
    click.echo("Admin: see ADMIN_USERNAME / ADMIN_PASSWORD in .env")
    click.echo("Sample box codes (save these - they are shown only once):")
    for code in codes:
        click.echo("  " + code)


def init_cli(app):
    @app.cli.command("seed")
    def seed_command():
        """Populate the database with demo customers, codes and rewards."""
        _seed_demo_data()


app = create_app()
init_cli(app)


if __name__ == "__main__":
    app.run(debug=True)
