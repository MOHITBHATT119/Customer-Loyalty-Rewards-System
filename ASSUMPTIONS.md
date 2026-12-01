# Assumptions

The prompt leaves most of the product details open ("a factory that produces physical products sold in boxes"). Here are the decisions I made to fill in those gaps and why they seemed practical for this kind of business.

## 1. Using printed 12-character codes inside boxes
Factories usually sell through distributors and retail shops, so they never see store receipts directly. Asking customers to upload receipt photos would require manual review or OCR, and still would not tell you which specific box came from the factory. Printing a unique 12-character code (`ABCD-EFGH-JKLM`) inside or on each sealed box works regardless of where the customer bought it.

I also restricted the alphabet to 30 characters (`ABCDEFGHJKLMNPQRSTUVWXYZ23456789`), leaving out `I`, `O`, `0`, and `1` so nobody misreads a printout.

## 2. Storing code hashes instead of plaintext
Once a batch of codes is generated, the owner sees the plaintext list once (and can download a CSV for the printer). After that, the database only keeps the SHA-256 hash (`code_hash`) and the last 4 characters (`code_hint`). If someone ever leaks the database, they cannot pull out unused codes and redeem them, while the 4-character hint is still enough for support or debugging. Because the codes are random 12-character strings (~$30^{12}$ possibilities), a straight SHA-256 hash lets us look them up quickly in SQLite without needing per-row salts.

## 3. Forgiving code input formatting
Customers often type codes in lowercase or leave out the dashes. `normalize_code()` strips non-alphanumeric characters and converts everything to uppercase before hashing, so `abcd efgh jklm` works just as well as `ABCD-EFGH-JKLM`.

## 4. Flat points per box and an append-only ledger
Rather than keeping a single `points` integer column on `users`, every point change goes into `points_ledger` (positive for claimed boxes or refunds, negative for redemptions). A user's balance is `SUM(delta)`. It is slightly more SQL than a counter column, but it means you can always trace where every point came from.

Each box currently awards a flat `POINTS_PER_BOX` (default `10`, configurable in `.env`). If the factory later sells different box sizes, adding a `points_value` column to `batches` would be straightforward.

## 5. Stopping fraud and code sharing
To keep people from guessing codes or reusing a friend's box:
- Claiming updates the row atomically with `WHERE status = 'unused' AND expires_at > datetime('now')`, so concurrent requests cannot double-claim a code.
- Failed claims are counted in `audit_log` and locked out after 5 misses in 10 minutes (`RATE_LIMIT_MAX_ATTEMPTS` and `RATE_LIMIT_WINDOW_MINUTES`), checked by both `user_id` and `ip_address` so creating extra accounts from the same IP does not bypass the limit.
- Codes expire after 365 days by default (`CODE_EXPIRY_DAYS`).
- The owner can void an individual unused code or all unused codes in a batch if boxes are lost, damaged, or recalled.
- Redeeming a reward uses `BEGIN IMMEDIATE` in SQLite so two rapid clicks cannot spend the same balance twice.

## 6. Two-step reward fulfillment
When a customer redeems points, stock goes down right away and they get a `RDM-XXXX-XXXX` voucher code with status `active`. Since physical rewards have to be packed or applied manually, the factory owner marks them `fulfilled` later (or `void` if cancelled, which puts the item back in stock and refunds the points).

## 7. Accounts and admin setup
Customers register normally on `/register`. The factory owner's `admin` account is created automatically on startup using `ADMIN_USERNAME` and `ADMIN_PASSWORD` from `.env`, so nobody can sign up as an admin through the public registration form.
