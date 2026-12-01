# BoxRewards — Customer Loyalty Rewards System

BoxRewards is a web application built for a factory that sells physical products in boxes. Every box is printed with a unique 12-character claim code. Customers create an account, enter codes from boxes they bought to collect points, and redeem those points for rewards. The factory owner gets a separate admin portal to generate printable code batches, manage the reward catalogue, fulfill redemptions, and monitor suspicious claim attempts.

## How It Addresses the Core Requirements

- **Proof of purchase:** Each box carries a unique, single-use 12-character code (`ABCD-EFGH-JKLM`) from a 30-character unambiguous alphabet. Codes are generated in batches and exported as CSV for printing on packaging.
- **Fraud & reuse prevention:**
  - Plaintext box codes are shown once when generated and stored only as SHA-256 hashes (`code_hash`), with a 4-character suffix (`code_hint`) for admin reference.
  - Claiming uses an atomic conditional `UPDATE ... WHERE status = 'unused' AND expires_at > datetime('now')`, so concurrent requests or two different accounts cannot claim the same code.
  - Failed claim attempts are rate-limited per user and IP address and logged in `audit_log`.
  - Point redemptions run inside `BEGIN IMMEDIATE` transactions to prevent double-spending, and admins can void lost/recalled codes or batches at any time.
- **Factory owner management & monitoring:**
  - KPI overview (available/claimed/expired codes, points issued vs. redeemed, active customers, pending redemptions, 24h failed attempts).
  - Batch generation (1–500 codes at a time with one-click CSV download) and batch/code voiding.
  - Reward catalogue management (create rewards, adjust stock, show/hide items).
  - Redemption fulfillment and void/refund workflow.
  - Full audit log highlighting failed attempts and IP addresses.

## Tech Stack

- **Backend:** Python 3, Flask 3
- **Database:** SQLite (with `sqlite3` and foreign keys enabled)
- **Frontend:** Server-rendered Jinja2 templates + Bootstrap 5
- **Config:** `python-dotenv`
- **Testing:** `unittest` / `pytest` using Flask's test client and isolated temporary SQLite databases

## Setup & Run Instructions

1. Clone the repository and enter the project directory:
   ```bash
   git clone https://github.com/MOHITBHATT119/Customer-Loyalty-Rewards-System.git
   cd Customer-Loyalty-Rewards-System
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Create your local `.env` file from the template and fill in your own values:
   ```bash
   cp .env.example .env
   ```
   Make sure to replace `SECRET_KEY` and `ADMIN_PASSWORD` in `.env` before running outside local development.

4. Seed demo data (optional — creates sample customers `alice`/`bob`, a 12-code launch batch printed to the terminal once, and 3 starter rewards):
   ```bash
   flask --app app seed
   ```

5. Start the development server:
   ```bash
   flask --app app run --debug
   ```
   Open `http://127.0.0.1:5000` in your browser.

