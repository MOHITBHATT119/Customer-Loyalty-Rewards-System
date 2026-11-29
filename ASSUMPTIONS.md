# Assumptions & Design Decisions

The prompt leaves several operational details open ("a factory that produces physical products sold in boxes"). Below are the gaps I filled and why each option was chosen.

## 1. Proof of Purchase: Printed 12-Character Box Codes

- **Choice:** Each product box includes a unique 12-character alphanumeric code (`ABCD-EFGH-JKLM`) generated from a 30-character alphabet (`ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, omitting `I`, `O`, `0`, `1`).
- **Why:** A factory usually sells through distributors and retail stores, so it does not have direct access to retail POS receipts. Putting a unique code inside or on the sealed box is independent of the retailer, requires no receipt OCR, and avoids hard-to-read characters when customers type the code manually.
- **Alternative considered:** Receipt photo uploads or QR codes only. Photo verification adds manual review overhead, and QR-only links still break if a customer's camera cannot scan a creased label—typing 12 characters works everywhere.

## 2. Code Storage & Printing Workflow

- **Choice:** Plaintext box codes are displayed once on creation (with a client-side CSV download button) and stored in SQLite only as normalized SHA-256 digests (`code_hash`) plus the last 4 characters (`code_hint`).
- **Why:** If the database is ever leaked, attackers cannot recover unclaimed box codes. Keeping the last 4 characters lets the owner identify codes in support tickets or audit logs without exposing the full secret. Because box codes are high-entropy random strings ($30^{12} \approx 5.3 \times 10^{17}$ combinations), fast SHA-256 hashing is sufficient without slow per-row salting, while still allowing indexed O(1) lookups.

## 3. Input Normalization

- **Choice:** Codes are normalized before hashing by uppercasing and stripping spaces/hyphens (`abcd efgh jklm` and `ABCD-EFGH-JKLM` map to the same hash).
- **Why:** Reduces customer support friction from accidental lowercase letters or missing hyphens without weakening entropy.

## 4. Points System & Ledger Model

- **Choice:** Every valid box earns a configurable flat number of points (`POINTS_PER_BOX`, default `10`), recorded as rows in an append-only `points_ledger` table rather than a mutable `balance` integer on `users`.
- **Why:** An append-only ledger gives a complete audit trail of how a customer reached their current balance (claims, redemptions, and void refunds) and makes balance inconsistencies easy to spot. Flat points per box keeps the rules simple for a single-product factory; batch-specific point tiers could be added later as a column on `batches`.

## 5. Fraud, Reuse, and Abuse Prevention

- **Choice:**
  - Single-use enforcement via an atomic SQL `UPDATE codes SET status = 'claimed' ... WHERE code_hash = ? AND status = 'unused' AND expires_at > datetime('now')`.
  - Per-user and per-IP sliding-window rate limiting on failed claims (`RATE_LIMIT_MAX_ATTEMPTS=5` within `RATE_LIMIT_WINDOW_MINUTES=10`).
  - Default code expiry of 365 days (`CODE_EXPIRY_DAYS=365`).
  - Ability for the factory owner to void an individual unused code or all unused codes in a recalled/stolen batch.
  - Immediate SQLite write transactions (`BEGIN IMMEDIATE`) during reward redemption so concurrent clicks cannot double-spend a user's balance.
- **Why:** A factory promotion must handle both casual code sharing ("I gave my code to a friend") and automated guessing scripts. Atomic SQL updates stop race conditions without an external lock service.

## 6. Reward Fulfillment Lifecycle

- **Choice:** Redeeming points generates a `RDM-XXXX-XXXX` voucher code, deducts stock immediately, and creates a redemption with status `active`. The factory owner later marks it `fulfilled` (once shipped/applied) or `void` (which restores stock and refunds points).
- **Why:** Physical rewards (like a free product box or branded merchandise) cannot be fulfilled instantaneously at click time, so separating `active` from `fulfilled` models real warehouse fulfillment.

## 7. Authentication & Roles

- **Choice:** Two roles (`customer` and `admin`), where customers self-register and the factory owner admin account is bootstrapped from `.env` (`ADMIN_USERNAME`, `ADMIN_PASSWORD`) on first run.
- **Why:** Prevents anyone from registering themselves as an admin via the public `/register` page while keeping initial setup effortless.
