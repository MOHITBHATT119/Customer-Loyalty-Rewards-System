"""Authentication, registration and access-control helpers."""

from functools import wraps

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db, query_one

bp = Blueprint("auth", __name__)


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return query_one("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None or user["role"] != "admin":
            flash("You do not have permission to view that page.", "danger")
            return redirect(url_for("customer.dashboard"))
        return view(*args, **kwargs)

    return wrapped


def _safe_next_url(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not username or not email or not password:
            flash("All fields are required.", "danger")
        elif len(username) < 3 or len(username) > 30:
            flash("Username must be between 3 and 30 characters.", "danger")
        elif "@" not in email or "." not in email.split("@")[-1]:
            flash("Please enter a valid email address.", "danger")
        elif password != confirm:
            flash("Passwords do not match.", "danger")
        elif len(password) < 8:
            flash("Use at least 8 characters for your password.", "danger")
        else:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (username, email, password_hash) "
                    "VALUES (?, ?, ?)",
                    (username, email, generate_password_hash(password)),
                )
                db.commit()
            except db.IntegrityError:
                flash("That username or email is already registered.", "danger")
            else:
                flash("Account created. You can log in now.", "success")
                return redirect(url_for("auth.login"))

    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("identity", "").strip()
        password = request.form.get("password", "")
        user = query_one(
            "SELECT * FROM users "
            "WHERE (username = ? OR email = ?) AND is_active = 1",
            (identity, identity.lower()),
        )
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            flash("Welcome back, {}.".format(user["username"]), "success")
            next_url = _safe_next_url(request.args.get("next"))
            return redirect(
                next_url
                or url_for("admin.dashboard" if user["role"] == "admin" else "customer.dashboard")
            )
        db = get_db()
        db.execute(
            "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
            "VALUES (?, 'login', 0, ?, ?)",
            (user["id"] if user else None, "failed login for " + (identity[:40] or "unknown"), request.remote_addr),
        )
        db.commit()
        flash("Invalid username/email or password.", "danger")

    return render_template("login.html")


@bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))
