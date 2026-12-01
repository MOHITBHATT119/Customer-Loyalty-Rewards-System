"""Factory-owner area: monitoring, code batches and reward management."""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from auth import admin_required
from db import get_db, query_all, query_one
from security import code_hint, generate_box_code, hash_code

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@admin_required
def dashboard():
    stats = query_one(
        "SELECT "
        " (SELECT COUNT(*) FROM codes) AS total_codes,"
        " (SELECT COUNT(*) FROM codes WHERE status = 'claimed') AS claimed_codes,"
        " (SELECT COUNT(*) FROM codes WHERE status = 'unused' "
        "   AND expires_at > datetime('now')) AS available_codes,"
        " (SELECT COUNT(*) FROM codes WHERE expires_at <= datetime('now') "
        "   AND status = 'unused') AS expired_codes,"
        " (SELECT COALESCE(SUM(delta), 0) FROM points_ledger "
        "   WHERE delta > 0) AS points_issued,"
        " (SELECT COALESCE(-SUM(delta), 0) FROM points_ledger "
        "   WHERE delta < 0) AS points_redeemed,"
        " (SELECT COUNT(*) FROM users WHERE role = 'customer' "
        "   AND is_active = 1) AS customers,"
        " (SELECT COUNT(*) FROM redemptions WHERE status = 'active') "
        "   AS pending_rewards,"
        " (SELECT COUNT(*) FROM audit_log WHERE success = 0 "
        "   AND created_at > datetime('now', '-1 day')) AS failed_24h"
    )
    top_customers = query_all(
        "SELECT u.id, u.username, COALESCE(SUM(l.delta), 0) AS balance "
        "FROM users u LEFT JOIN points_ledger l ON l.user_id = u.id "
        "WHERE u.role = 'customer' "
        "GROUP BY u.id ORDER BY balance DESC LIMIT 5"
    )
    recent = query_all(
        "SELECT a.*, u.username FROM audit_log a "
        "LEFT JOIN users u ON u.id = a.user_id "
        "ORDER BY a.id DESC LIMIT 10"
    )
    recent_batches = query_all(
        "SELECT b.id, b.name, b.quantity, "
        " (SELECT COUNT(*) FROM codes c WHERE c.batch_id = b.id AND c.status = 'claimed') AS claimed "
        "FROM batches b ORDER BY b.id DESC LIMIT 4"
    )
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        top_customers=top_customers,
        recent=recent,
        recent_batches=recent_batches,
    )


@bp.route("/batches", methods=["GET", "POST"])
@admin_required
def batches():
    if request.method == "POST":
        try:
            quantity = int(request.form.get("quantity", "0"))
        except ValueError:
            quantity = 0
        name = request.form.get("name", "").strip() or "Unnamed batch"
        if not 1 <= quantity <= 500:
            flash("Batch size must be between 1 and 500.", "danger")
        else:
            db = get_db()
            expires = (
                datetime.now(timezone.utc) + timedelta(days=current_app.config["CODE_EXPIRY_DAYS"])
            ).strftime("%Y-%m-%d %H:%M:%S")
            cursor = db.execute(
                "INSERT INTO batches (name, quantity, expires_at, created_by) "
                "VALUES (?, ?, ?, ?)",
                (name, quantity, expires, current_user_id()),
            )
            batch_id = cursor.lastrowid
            plain_codes = []
            for _ in range(quantity):
                code = generate_box_code()
                db.execute(
                    "INSERT INTO codes (batch_id, code_hash, code_hint, expires_at) "
                    "VALUES (?, ?, ?, ?)",
                    (batch_id, hash_code(code), code_hint(code), expires),
                )
                plain_codes.append(code)
            db.execute(
                "INSERT INTO audit_log (user_id, action, success, detail) "
                "VALUES (?, 'create_batch', 1, ?)",
                (current_user_id(), "{} x {}".format(name, quantity)),
            )
            db.commit()
            # Shown once: after this the database only holds the hashes.
            return render_template("admin/batch_created.html", codes=plain_codes, name=name)

    rows = query_all(
        "SELECT b.*, u.username AS created_by_name, "
        " (SELECT COUNT(*) FROM codes c WHERE c.batch_id = b.id "
        "   AND c.status = 'claimed') AS claimed, "
        " (SELECT COUNT(*) FROM codes c WHERE c.batch_id = b.id "
        "   AND c.status = 'unused') AS unused "
        "FROM batches b JOIN users u ON u.id = b.created_by "
        "ORDER BY b.id DESC"
    )
    return render_template("admin/batches.html", batches=rows)


@bp.route("/batches/<int:batch_id>/void", methods=["POST"])
@admin_required
def void_batch(batch_id):
    db = get_db()
    batch = query_one("SELECT id, name FROM batches WHERE id = ?", (batch_id,))
    if batch is None:
        flash("Batch not found.", "danger")
        return redirect(url_for("admin.batches"))
    res = db.execute(
        "UPDATE codes SET status = 'void' WHERE batch_id = ? AND status = 'unused'",
        (batch_id,),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
        "VALUES (?, 'void_batch', 1, ?, ?)",
        (current_user_id(), "{} ({} unused codes voided)".format(batch["name"], res.rowcount), request.remote_addr),
    )
    db.commit()
    flash("Voided {} unused code(s) in batch '{}'.".format(res.rowcount, batch["name"]), "info")
    return redirect(url_for("admin.batches"))


def current_user_id():
    from auth import current_user

    return current_user()["id"]


@bp.route("/codes")
@admin_required
def codes():
    status = request.args.get("status", "all")
    query_text = request.args.get("q", "").strip()
    clauses = []
    params = []
    if status in ("unused", "claimed", "void"):
        clauses.append("c.status = ?")
        params.append(status)
    if query_text:
        like = "%" + query_text + "%"
        clauses.append("(c.code_hint LIKE ? OR b.name LIKE ? OR COALESCE(u.username, '') LIKE ?)")
        params.extend([like, like, like])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = query_all(
        "SELECT c.id, c.code_hint, c.status, c.created_at, c.claimed_at, "
        "c.expires_at, b.name AS batch_name, u.username AS claimed_by "
        "FROM codes c JOIN batches b ON b.id = c.batch_id "
        "LEFT JOIN users u ON u.id = c.claimed_by "
        + where + " ORDER BY c.id DESC LIMIT 200",
        tuple(params),
    )
    return render_template("admin/codes.html", codes=rows, status=status, q=query_text)


@bp.route("/codes/<int:code_id>/void", methods=["POST"])
@admin_required
def void_code(code_id):
    db = get_db()
    code_row = query_one("SELECT id, code_hint, status FROM codes WHERE id = ?", (code_id,))
    if code_row is None:
        flash("Code not found.", "danger")
        return redirect(url_for("admin.codes"))
    res = db.execute(
        "UPDATE codes SET status = 'void' WHERE id = ? AND status = 'unused'",
        (code_id,),
    )
    if res.rowcount == 1:
        db.execute(
            "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
            "VALUES (?, 'void_code', 1, ?, ?)",
            (current_user_id(), "voided code ...{}".format(code_row["code_hint"]), request.remote_addr),
        )
        db.commit()
        flash("Code ...{} marked as void.".format(code_row["code_hint"]), "info")
    else:
        flash("Only unused codes can be voided.", "warning")
    return redirect(url_for("admin.codes", status=request.form.get("status", "all")))


@bp.route("/rewards", methods=["GET", "POST"])
@admin_required
def rewards():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        cost_raw = request.form.get("point_cost", "0")
        stock_raw = request.form.get("stock", "0")
        description = request.form.get("description", "").strip()
        try:
            cost, stock = int(cost_raw), int(stock_raw)
        except ValueError:
            cost, stock = 0, -1
        if not name or cost <= 0 or stock < 0:
            flash("Enter a name, a positive cost and a non-negative stock.", "danger")
        else:
            db = get_db()
            db.execute(
                "INSERT INTO rewards (name, description, point_cost, stock) "
                "VALUES (?, ?, ?, ?)",
                (name, description, cost, stock),
            )
            db.commit()
            flash("Reward added.", "success")
        return redirect(url_for("admin.rewards"))

    rows = query_all("SELECT * FROM rewards ORDER BY point_cost")
    return render_template("admin/rewards.html", rewards=rows)


@bp.route("/rewards/<int:reward_id>/toggle", methods=["POST"])
@admin_required
def toggle_reward(reward_id):
    db = get_db()
    db.execute(
        "UPDATE rewards SET is_active = CASE is_active WHEN 1 THEN 0 ELSE 1 END "
        "WHERE id = ?",
        (reward_id,),
    )
    db.commit()
    flash("Reward availability updated.", "info")
    return redirect(url_for("admin.rewards"))


@bp.route("/rewards/<int:reward_id>/stock", methods=["POST"])
@admin_required
def update_stock(reward_id):
    try:
        stock = int(request.form.get("stock", "-1"))
    except ValueError:
        stock = -1
    if stock < 0:
        flash("Stock cannot be negative.", "danger")
    else:
        db = get_db()
        db.execute("UPDATE rewards SET stock = ? WHERE id = ?", (stock, reward_id))
        db.commit()
        flash("Stock updated.", "success")
    return redirect(url_for("admin.rewards"))


@bp.route("/redemptions")
@admin_required
def redemptions():
    status = request.args.get("status", "all")
    query_text = request.args.get("q", "").strip()
    clauses = []
    params = []
    if status in ("active", "fulfilled", "void"):
        clauses.append("r.status = ?")
        params.append(status)
    if query_text:
        like = "%" + query_text + "%"
        clauses.append("(r.redemption_code LIKE ? OR u.username LIKE ? OR rw.name LIKE ?)")
        params.extend([like, like, like])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = query_all(
        "SELECT r.*, u.username, rw.name AS reward_name FROM redemptions r "
        "JOIN users u ON u.id = r.user_id "
        "JOIN rewards rw ON rw.id = r.reward_id "
        + where + " ORDER BY r.id DESC LIMIT 200",
        tuple(params),
    )
    return render_template("admin/redemptions.html", redemptions=rows, status=status, q=query_text)


@bp.route("/redemptions/<int:redemption_id>/fulfill", methods=["POST"])
@admin_required
def fulfill(redemption_id):
    db = get_db()
    res = db.execute(
        "UPDATE redemptions SET status = 'fulfilled', "
        "fulfilled_at = datetime('now') WHERE id = ? AND status = 'active'",
        (redemption_id,),
    )
    if res.rowcount == 1:
        db.execute(
            "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
            "VALUES (?, 'fulfill_redemption', 1, ?, ?)",
            (current_user_id(), "fulfilled redemption #{}".format(redemption_id), request.remote_addr),
        )
        db.commit()
        flash("Redemption marked as fulfilled.", "success")
    else:
        flash("Redemption is not active.", "warning")
    return redirect(url_for("admin.redemptions"))


@bp.route("/redemptions/<int:redemption_id>/void", methods=["POST"])
@admin_required
def void_redemption(redemption_id):
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    row = query_one(
        "SELECT id, user_id, reward_id, points_spent, redemption_code, status "
        "FROM redemptions WHERE id = ?",
        (redemption_id,),
    )
    if row is None or row["status"] != "active":
        db.rollback()
        flash("Only active redemptions can be voided.", "warning")
        return redirect(url_for("admin.redemptions"))

    db.execute("UPDATE redemptions SET status = 'void' WHERE id = ?", (redemption_id,))
    db.execute("UPDATE rewards SET stock = stock + 1 WHERE id = ?", (row["reward_id"],))
    db.execute(
        "INSERT INTO points_ledger (user_id, delta, reason, ref_type, ref_id) "
        "VALUES (?, ?, ?, 'redemption_void', ?)",
        (row["user_id"], row["points_spent"], "Refund: voided " + row["redemption_code"], redemption_id),
    )
    db.execute(
        "INSERT INTO audit_log (user_id, action, success, detail, ip_address) "
        "VALUES (?, 'void_redemption', 1, ?, ?)",
        (current_user_id(), "voided " + row["redemption_code"], request.remote_addr),
    )
    db.commit()
    flash("Redemption voided, stock restored, and points refunded.", "info")
    return redirect(url_for("admin.redemptions"))


@bp.route("/audit")
@admin_required
def audit():
    rows = query_all(
        "SELECT a.*, u.username FROM audit_log a "
        "LEFT JOIN users u ON u.id = a.user_id "
        "ORDER BY a.id DESC LIMIT 300"
    )
    return render_template("admin/audit.html", entries=rows)
