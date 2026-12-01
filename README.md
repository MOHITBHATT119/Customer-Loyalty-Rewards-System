# BoxRewards

BoxRewards is a loyalty rewards web app for a factory that sells physical products in boxes. Each box gets a unique 12-character code printed on it. Customers sign up, type in codes from the boxes they buy to earn points, and swap those points for rewards. On the other side, the factory owner gets an admin panel to generate code batches, manage rewards and stock, mark orders as fulfilled, and keep an eye on failed or suspicious claims.

## What it covers

- **Proof of purchase:** Every box carries a one-time 12-character code (`ABCD-EFGH-JKLM`) generated from a 30-character alphabet that skips ambiguous characters (`I`, `O`, `0`, `1`). Codes are created in batches and can be downloaded as a CSV for printing.
- **Preventing reuse and fraud:**
  - Plaintext codes are only shown once when a batch is created. The database stores SHA-256 hashes (`code_hash`) plus the last 4 characters (`code_hint`) for reference.
  - Code claiming uses a single conditional SQL `UPDATE` (`WHERE status = 'unused' AND expires_at > datetime('now')`), so two people or concurrent requests cannot claim the same box.
  - Repeated invalid guesses trigger a temporary lockout per user and IP address, and all attempts go into `audit_log`.
  - Reward redemptions run inside `BEGIN IMMEDIATE` transactions so points cannot be double-spent, and the owner can void individual codes or whole batches if stock gets lost or recalled.
- **Owner dashboard and management:**
  - Overview page with code counts, points issued vs. redeemed, active customers, pending redemptions, and 24-hour failed attempts.
  - Batch creation (1 to 500 codes at a time with CSV export) and one-click voiding for unused codes.
  - Reward catalogue controls (add rewards, update stock, hide/show items).
  - Redemption fulfillment and void/refund handling.
  - Full activity log highlighting failed attempts and IP addresses.

## Tech stack

- Python 3 + Flask 3
- SQLite (`sqlite3`, foreign keys enabled)
- Jinja2 templates + Bootstrap 5
- `python-dotenv`
- `unittest` and `pytest` for automated tests

## Getting started locally

1. Clone the repository:
   ```bash
   git clone https://github.com/MOHITBHATT119/Customer-Loyalty-Rewards-System.git
   cd Customer-Loyalty-Rewards-System
   ```

2. Set up a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and update the secret key and admin password:
   ```bash
   cp .env.example .env
   ```

4. (Optional) Seed sample customers (`alice` and `bob`), 12 starter box codes (printed once to your terminal), and 3 rewards:
   ```bash
   flask --app app seed
   ```

5. Run the app:
   ```bash
   flask --app app run --debug
   ```
   Then open `http://127.0.0.1:5000`.

