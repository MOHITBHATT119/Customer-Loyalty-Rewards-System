# AI Collaboration Log

This file records the main prompts I used while designing and building BoxRewards, along with cases where the AI made mistakes that I caught and fixed.

---

## 1. Framing the Problem & Filling Requirements Gaps
**Prompt:** *"A factory sells physical products in boxes and wants a customer loyalty rewards system. Suggest a simple proof-of-purchase mechanism that works without retail store integration, plus what fraud vectors we need to block."*  
**Outcome:** Chose unique 12-character printed box codes (`ABCD-EFGH-JKLM`) using an unambiguous 30-character alphabet, combined with hashed storage, atomic single-use SQL updates, and rate limiting. Documented these decisions in `ASSUMPTIONS.md`.

## 2. Database Schema & Ledger Design
**Prompt:** *"Design a SQLite schema for users, box code batches, individual codes, a points ledger, rewards, redemptions, and an audit log."*  
**Outcome:** Generated the 7-table schema in `db.py` using an append-only `points_ledger` instead of a mutable `balance` column on `users`, and storing only `code_hash` + `code_hint` in `codes`.

## 3. Application Factory, Blueprints, and Templates
**Prompt:** *"Scaffold a clean Flask 3 application with separate blueprints for auth, customer dashboard/claim/redeem, and admin batch/reward/audit views using Bootstrap 5."*  
**Outcome:** Created `app.py`, `auth.py`, `customer.py`, `admin.py`, `main.py`, and the Jinja2 templates under `templates/`.

## 4. Mistake #1 — Broken `click` Import in `app.py` (Caught by Running Tests)
**What the AI wrote:** In `app.py`, the AI wrote `from flask import Flask, click, render_template` to register the `flask seed` CLI command.  
**How I noticed:** As soon as I ran `python -m unittest discover -s tests -v`, test collection crashed with:
`ImportError: cannot import name 'click' from 'flask'`. Flask 3 does not re-export `click` from the `flask` package namespace.  
**How I fixed it:** Changed the import in `app.py` to `import click` directly and `from flask import Flask, render_template`, and also replaced deprecated `datetime.utcnow()` calls with `datetime.now(timezone.utc)`.

## 5. Mistake #2 — Race Condition in `redeem()`, `WTF_CSRF_ENABLED` Left Unwired, and User-Only Rate Limit
**What the AI wrote:**
1. In `customer.py`, `redeem()` checked `balance_for(user["id"])` before acquiring a write lock, meaning two concurrent POST requests from the same customer could both pass the balance check and spend the same points twice.
2. `config.py` defined `WTF_CSRF_ENABLED = False` in `TestConfig`, but the AI never implemented any CSRF validation in `app.py` or CSRF tokens in HTML forms.
3. The `claim()` rate limit only counted failures by `user_id`, so someone creating multiple accounts from the same IP could bypass it.

**How I noticed:** While auditing `customer.py`, `config.py`, and the form templates before finalizing tests.  
**How I fixed it:** Wrapped `redeem()` in `BEGIN IMMEDIATE` so SQLite serializes balance checks and deductions, added session-backed CSRF verification in `app.py` (with `{{ csrf_token() }}` hidden inputs across all POST forms and `WTF_CSRF_ENABLED = False` respected in `TestConfig`), and updated the claim rate-limit query to match `(user_id = ? OR (? IS NOT NULL AND ip_address = ?))`.

## 6. Mistake #3 — Missing Admin Links, Unused `void` Status, Open Redirect, and `NULL` Ledger Reference
**What the AI wrote:**
- `templates/base.html` omitted links to `/admin/codes` and `/admin/redemptions`, leaving the owner with no navbar route to reach them.
- `codes` had `'void'` in its `CHECK` constraint and a `Void` filter tab in `admin/codes.html`, yet `admin.py` had no route to void a code or batch (nor to void/refund a pending redemption).
- `customer.py` inserted `ref_id = NULL` into `points_ledger` when claiming a code.
- `auth.py` redirected directly to `request.args.get("next")` on login without checking whether the target was an internal path (open redirect).

**How I noticed:** Manually walking through every admin workflow and checking every route/SQL query against the schema.  
**How I fixed it:** Added `Codes` and `Redemptions` to the admin navbar, added `void_code`, `void_batch`, and `void_redemption` routes (with audit logging and stock/point refunds), recorded the actual `code_id` in `points_ledger.ref_id`, added client-side CSV export on `batch_created.html`, and added `_safe_next_url()` in `auth.py`.

## 7. Expanding Tests & Fixing `pytest` Path Discovery
**Prompt:** *"Write end-to-end tests covering auth, claiming, code reuse/expiry, rate limiting, voiding codes/batches, redemption fulfillment/refunds, CSRF, and open-redirect protection."*  
**Mistake caught & fixed:** Running `pytest` directly initially failed with `ModuleNotFoundError: No module named 'app'` because the repository root was not on `sys.path`. Added `pytest.ini` with `pythonpath = .` and expanded `tests/test_app.py` to 22 tests, verifying that both `unittest` and `pytest` pass cleanly.
