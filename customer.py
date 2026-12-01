"""Customer-facing pages: claiming codes and spending points."""

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from auth import current_user, login_required
from db import balance_for, get_db, query_all, query_one
from security import generate_redemption_code, hash_code, normalize_code

bp = Blueprint("customer", __name__)


def _log_claim(user_id, success, detail, ip_address):
    get_db().execute(
        "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
        "VALUES (?, 'claim', ?, ?, ?)",
        (user_id, 1 if success else 0, detail, ip_address),
    )


@bp.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    activity = query_all(
        "SELECT delta, reason, ref_type, ref_id, created_at "
        "FROM points_ledger WHERE user_id = ? "
        "ORDER BY id DESC LIMIT 12",
        (user["id"],),
    )
    claimed = query_one(
        "SELECT COUNT(*) AS n FROM codes WHERE claimed_by = ?", (user["id"],)
    )["n"]
    redeemed = query_one(
        "SELECT COUNT(*) AS n FROM redemptions WHERE user_id = ?", (user["id"],)
    )["n"]
    balance = balance_for(user["id"])
    rewards = query_all(
        "SELECT * FROM rewards WHERE is_active = 1 AND stock > 0 "
        "AND point_cost <= ? ORDER BY point_cost LIMIT 4",
        (balance,),
    )
    catalogue_preview = query_all(
        "SELECT * FROM rewards WHERE is_active = 1 AND stock > 0 "
        "ORDER BY point_cost LIMIT 4"
    )
    return render_template(
        "dashboard.html",
        balance=balance,
        activity=activity,
        claimed=claimed,
        redeemed=redeemed,
        rewards=rewards,
        catalogue_preview=catalogue_preview,
        points_per_box=current_app.config["POINTS_PER_BOX"],
    )


@bp.route("/claim", methods=["POST"])
@login_required
def claim():
    user = current_user()
    raw_code = request.form.get("code", "")
    normalized = normalize_code(raw_code)
    db = get_db()
    ip_address = request.remote_addr

    # Lock out repeated failures per user or IP to slow down code guessing.
    window = current_app.config["RATE_LIMIT_WINDOW"]
    max_attempts = current_app.config["RATE_LIMIT_MAX"]
    failures = query_one(
        "SELECT COUNT(*) AS n FROM audit_log "
        "WHERE (user_id = ? OR (? IS NOT NULL AND ip_address = ?)) "
        "AND action = 'claim' AND success = 0 "
        "AND created_at > datetime('now', ?)",
        (user["id"], ip_address, ip_address, "-{} minutes".format(window)),
    )["n"]
    if failures >= max_attempts:
        flash("Too many failed attempts. Please wait a few minutes and try again.", "danger")
        return redirect(url_for("customer.dashboard"))

    if len(normalized) != 12:
        _log_claim(user["id"], False, "malformed code", ip_address)
        db.commit()
        flash("That code does not look right - check the 12 characters on the box.", "danger")
        return redirect(url_for("customer.dashboard"))

    code_hash = hash_code(raw_code)
    # The single UPDATE is atomic: two customers cannot both win the same code.
    result = db.execute(
        "UPDATE codes SET status = 'claimed', claimed_by = ?, "
        "claimed_at = datetime('now') "
        "WHERE code_hash = ? AND status = 'unused' "
        "AND expires_at > datetime('now')",
        (user["id"], code_hash),
    )

    if result.rowcount == 1:
        claimed_row = query_one("SELECT id FROM codes WHERE code_hash = ?", (code_hash,))
        award = current_app.config["POINTS_PER_BOX"]
        db.execute(
            "INSERT INTO points_ledger (user_id, delta, reason, ref_type, ref_id) "
            "VALUES (?, ?, 'Box code claimed', 'code', ?)",
            (user["id"], award, claimed_row["id"] if claimed_row else None),
        )
        _log_claim(user["id"], True, "code ...{} accepted".format(normalized[-4:]), ip_address)
        db.commit()
        flash("Code accepted. You earned {} points!".format(award), "success")
    else:
        existing = query_one("SELECT status FROM codes WHERE code_hash = ?", (code_hash,))
        if existing and existing["status"] == "claimed":
            reason, message = "code already used", "That code has already been claimed."
        elif existing and existing["status"] == "void":
            reason, message = "code voided", "That code is no longer valid."
        else:
            reason, message = "unknown or expired code", "That code is not valid (or has expired)."
        _log_claim(user["id"], False, reason, ip_address)
        db.commit()
        flash(message, "danger")

    return redirect(url_for("customer.dashboard"))


@bp.route("/rewards")
@login_required
def rewards():
    items = query_all(
        "SELECT * FROM rewards WHERE is_active = 1 ORDER BY point_cost"
    )
    return render_template(
        "rewards.html",
        rewards=items,
        balance=balance_for(current_user()["id"]),
    )


@bp.route("/redeem/<int:reward_id>", methods=["POST"])
@login_required
def redeem(reward_id):
    user = current_user()
    db = get_db()
    # Acquire an immediate write lock so concurrent requests cannot double-spend points.
    db.execute("BEGIN IMMEDIATE")
    reward = query_one(
        "SELECT * FROM rewards WHERE id = ? AND is_active = 1", (reward_id,)
    )
    if reward is None:
        db.rollback()
        flash("That reward is no longer available.", "danger")
        return redirect(url_for("customer.rewards"))

    if balance_for(user["id"]) < reward["point_cost"]:
        db.rollback()
        flash("You do not have enough points for that reward yet.", "warning")
        return redirect(url_for("customer.rewards"))

    redemption_code = generate_redemption_code()
    stock_update = db.execute(
        "UPDATE rewards SET stock = stock - 1 "
        "WHERE id = ? AND stock > 0",
        (reward_id,),
    )
    if stock_update.rowcount != 1:
        db.rollback()
        flash("Sorry, that reward is out of stock.", "warning")
        return redirect(url_for("customer.rewards"))

    db.execute(
        "INSERT INTO points_ledger (user_id, delta, reason, ref_type, ref_id) "
        "VALUES (?, ?, ?, 'reward', ?)",
        (user["id"], -reward["point_cost"], "Redeemed: " + reward["name"], reward_id),
    )
    db.execute(
        "INSERT INTO redemptions "
        "(user_id, reward_id, points_spent, redemption_code) "
        "VALUES (?, ?, ?, ?)",
        (user["id"], reward_id, reward["point_cost"], redemption_code),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
        "VALUES (?, 'redeem', 1, ?, ?)",
        (user["id"], "redeemed " + reward["name"], request.remote_addr),
    )
    db.commit()
    flash("Reward unlocked! Your code is {}.".format(redemption_code), "success")
    return redirect(url_for("customer.redemptions"))


@bp.route("/my-rewards")
@login_required
def redemptions():
    rows = query_all(
        "SELECT r.*, rw.name AS reward_name FROM redemptions r "
        "JOIN rewards rw ON rw.id = r.reward_id "
        "WHERE r.user_id = ? ORDER BY r.id DESC",
        (current_user()["id"],),
    )
    return render_template("my_rewards.html", redemptions=rows)
