# BoxRewards

Loyalty rewards and purchase-verification platform for physical packaged goods. Each product box carries a unique single-use claim code; customers redeem codes for points and rewards, while factory administrators manage code batches, inventory, fulfillment, and fraud monitoring.

## Features

### Customer Portal
- **Box code redemption:** Single-use 12-character codes (`ABCD-EFGH-JKLM`) using an unambiguous 30-character alphabet (`I`, `O`, `0`, `1` excluded) with automatic input formatting and case-insensitive normalization.
- **Points ledger:** Append-only transaction ledger tracking every earned credit, reward redemption, and refund.
- **Rewards catalogue & vouchers:** Real-time unlock progress bars, stock-checked redemptions, and `RDM-XXXX-XXXX` voucher codes with one-click copy.

### Factory Owner Console (`/admin`)
- **Programme overview:** Live metrics for available/claimed/expired codes, points issued vs. redeemed, active customers, pending redemptions, batch uptake progress, and 24-hour failed claim counts.
- **Batch management:** Generate 1–500 box codes per batch with one-time plaintext display, clipboard copy, and CSV export for packaging print runs.
- **Code & batch revocation:** Search masked code hints (`****-****-XXXX`), filter by status, and void individual unused codes or entire recalled batches.
- **Catalogue & fulfillment:** Create rewards, update stock levels, toggle visibility, verify customer `RDM-` codes, mark orders `fulfilled`, or `void` active redemptions (automatically restoring stock and refunding points).
- **Security audit log:** Full trail of claims, failed logins, redemptions, and admin actions with IP addresses and highlighted failures.

### Security & Anti-Fraud Controls
- **Hashed code storage:** Plaintext box codes are never persisted; lookups use normalized SHA-256 digests (`code_hash`) alongside a 4-character `code_hint`.
- **Atomic single-use claims:** Conditional `UPDATE` statements (`WHERE status = 'unused' AND expires_at > datetime('now')`) eliminate race conditions and cross-account code sharing.
- **Transactional redemptions:** `BEGIN IMMEDIATE` SQLite locks prevent concurrent point double-spending.
- **Abuse protection:** Sliding-window rate limiting on failed claims (per user and IP address), session CSRF validation on all state-changing requests, and internal-only login redirect validation.

## Tech Stack

| Component | Technology |
| --- | --- |
| Backend | Python 3, Flask 3 (Blueprint architecture) |
| Database | SQLite (`sqlite3` with foreign-key enforcement) |
| Frontend | Jinja2, Bootstrap 5, custom dark-mode CSS (`Inter` & `JetBrains Mono`) |
| Configuration | `python-dotenv` |
| Testing | `unittest`, `pytest` |

## Project Structure

```text
.
├── app.py                  # App factory, CSRF checks, admin bootstrap, CLI seed
├── config.py               # Environment-backed Config and TestConfig
├── db.py                   # SQLite schema, connection lifecycle, query helpers
├── security.py             # Code generation, normalization, SHA-256 hashing
├── main.py                 # Public landing route
├── auth.py                 # Registration, login, logout, role decorators
├── customer.py             # Customer dashboard, box claims, reward redemptions
├── admin.py                # Owner overview, batches, codes, rewards, audit log
├── static/style.css        # Theme tokens, layout, and component styling
├── templates/              # Customer, auth, and admin Jinja2 templates
├── tests/test_app.py       # End-to-end test suite
├── .env.example            # Environment variable template
├── ARCHITECTURE.md         # Stack decisions, schema, and flow diagrams
├── ASSUMPTIONS.md          # Product and security design assumptions
└── AI_LOG.md               # Development prompts and defect fixes
```

## Configuration

Copy `.env.example` to `.env` and configure values for your environment:

| Variable | Default | Description |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-secret-change-me` | Flask session and CSRF signing secret (set a strong random value) |
| `DATABASE_PATH` | `loyalty.db` | Path to the SQLite database file |
| `ADMIN_USERNAME` | `admin` | Initial factory owner username created on first boot |
| `ADMIN_PASSWORD` | `admin123` | Initial factory owner password (change before production use) |
| `POINTS_PER_BOX` | `10` | Points awarded per valid box code |
| `CODE_EXPIRY_DAYS` | `365` | Default validity window for newly generated batches |
| `RATE_LIMIT_MAX_ATTEMPTS` | `5` | Failed claim attempts allowed before temporary lockout |
| `RATE_LIMIT_WINDOW_MINUTES` | `10` | Sliding window duration for claim rate limiting |
| `FLASK_DEBUG` | `0` | Enable Flask debug mode (`1` for local development only) |

## Setup & Running Locally

1. **Clone the repository**
   ```bash
   git clone https://github.com/MOHITBHATT119/Customer-Loyalty-Rewards-System.git
   cd Customer-Loyalty-Rewards-System
   ```

2. **Create a virtual environment and install dependencies**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   Update `SECRET_KEY` and `ADMIN_PASSWORD` in `.env`.

4. **Seed sample data (optional)**
   Creates demo customers (`alice`, `bob`), 3 starter rewards, and a 12-code launch batch printed once to stdout:
   ```bash
   flask --app app seed
   ```

5. **Start the server**
   ```bash
   flask --app app run
   ```
   Open `http://127.0.0.1:5000` in your browser.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — system structure, entity-relationship diagram, and claim flow
- [ASSUMPTIONS.md](ASSUMPTIONS.md) — design trade-offs and operational assumptions
- [AI_LOG.md](AI_LOG.md) — prompt log and defects caught during implementation
