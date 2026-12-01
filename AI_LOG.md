# AI Log

Notes on the main prompts I used to build BoxRewards and the places where the AI's output was broken or incomplete and needed fixing.

## 1. Designing the proof-of-purchase flow
**Prompt:** *"A factory sells physical products in boxes and wants a loyalty rewards system. Suggest a simple way for customers to prove they bought a product without integrating with retail store POS systems, and list the main fraud risks."*

We settled on unique 12-character codes printed on each box (`ABCD-EFGH-JKLM`) using an unambiguous 30-character alphabet, hashed with SHA-256 in the database, with single-use SQL updates and rate limiting. I wrote these decisions up in `ASSUMPTIONS.md`.

## 2. Database schema
**Prompt:** *"Write a SQLite schema for users, code batches, box codes, a points ledger, rewards, redemptions, and an audit log."*

This produced the 7-table layout in `db.py`. Using an append-only `points_ledger` instead of a mutable balance column made refunds and auditing much cleaner later on.

## 3. Initial Flask blueprint structure
**Prompt:** *"Build a minimal Flask 3 app with blueprints for auth, customer code claiming and rewards, and an admin panel for the factory owner using Bootstrap 5."*

This generated `app.py`, `auth.py`, `customer.py`, `admin.py`, `main.py`, and the Jinja templates.

## 4. Catching a broken import in `app.py` (AI mistake 1)
When I first ran `python -m unittest discover -s tests -v`, test discovery crashed before running a single test:

`ImportError: cannot import name 'click' from 'flask'`

The AI had written `from flask import Flask, click, render_template` in `app.py`, which does not work in Flask 3 because `click` is a separate package import. I fixed it to `import click` alongside `from flask import Flask, render_template`, and also swapped out `datetime.utcnow()` calls that threw Python 3.14 deprecation warnings for `datetime.now(timezone.utc)`.

## 5. Finding a race condition, unwired CSRF setting, and weak rate limit (AI mistake 2)
While reading through `customer.py` and `config.py`, I noticed three problems the AI missed:
1. `redeem()` called `balance_for(user["id"])` before starting a write transaction, so two simultaneous POST requests could both pass the balance check and double-spend points.
2. `TestConfig` in `config.py` defined `WTF_CSRF_ENABLED = False`, yet `app.py` had no CSRF check at all and none of the forms included a CSRF token.
3. The rate-limit query in `claim()` only checked `user_id`, so someone could create multiple accounts from the same IP to keep guessing codes.

To fix these, I added `BEGIN IMMEDIATE` in `redeem()`, added a lightweight session CSRF check in `app.py` (with `csrf_token()` inputs in every POST form), and changed the rate-limit query to match either `user_id` or `ip_address`.

## 6. Incomplete admin pages, open redirect, and NULL ledger links (AI mistake 3)
Clicking through the owner portal turned up a few more gaps in what the AI generated:
- The admin navbar in `templates/base.html` had no links to `/admin/codes` or `/admin/redemptions`, even though those routes existed.
- The `codes` table allowed `status = 'void'` and `admin/codes.html` had a `Void` filter tab, but there was no button or route anywhere to actually void a code or a batch (and no way to void/refund a redemption).
- `customer.py` left `ref_id` as `NULL` in `points_ledger` when claiming a box code.
- `auth.py` passed `request.args.get("next")` straight into `redirect()`, allowing an external open redirect on `/login?next=https://...`.

I added the missing navbar links, implemented `void_code`, `void_batch`, and `void_redemption` in `admin.py`, added a client-side CSV download button on `batch_created.html`, stored the real `code_id` in `points_ledger.ref_id`, and added `_safe_next_url()` in `auth.py`.

## 7. Expanding the test suite and fixing `pytest`
**Prompt:** *"Add tests for code normalization, voiding codes and batches, fulfilling and voiding redemptions, CSRF blocking, and open redirect prevention."*

Running `pytest` directly initially failed with `ModuleNotFoundError: No module named 'app'` because the repo root was not on `sys.path`. Adding `pytest.ini` with `pythonpath = .` fixed it, and all 22 tests now pass under both `unittest` and `pytest`.
