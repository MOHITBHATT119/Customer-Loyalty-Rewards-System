"""Landing page."""

from flask import Blueprint, redirect, render_template, url_for

from auth import current_user

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()
    if user and user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))
    if user:
        return redirect(url_for("customer.dashboard"))
    return render_template("home.html")
