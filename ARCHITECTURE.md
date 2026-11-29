# Architecture

## Stack Choice & Reasoning

| Layer | Choice | Why |
| --- | --- | --- |
| Backend | Python 3 + Flask 3 | Lightweight blueprint structure (`main`, `auth`, `customer`, `admin`), straightforward session auth, zero unnecessary boilerplate |
| Database | SQLite (`sqlite3`) | Single-file persistence with ACID transactions (`BEGIN IMMEDIATE`), foreign-key constraints, and easy local/test setup |
| Frontend | Jinja2 + Bootstrap 5 | Server-rendered HTML avoids a separate build step or CORS setup while keeping pages clean and mobile-friendly |
| Config | `python-dotenv` | Keeps secrets and tuneable programme rules (`POINTS_PER_BOX`, `RATE_LIMIT_MAX_ATTEMPTS`, etc.) in `.env` |
| Tests | `unittest` / `pytest` | Built-in test runner with isolated temporary SQLite DBs per test case |

## Application Structure

- `app.py` — Application factory (`create_app`), CSRF protection (`before_request` + `csrf_token` helper), initial admin bootstrap, and `flask --app app seed` CLI command.
- `config.py` — Environment-backed `Config` and `TestConfig`.
- `db.py` — SQLite schema initialization, per-request connection handling (`g.db`), and query/balance helpers.
- `security.py` — Cryptographic code generation (`secrets.choice`), normalization, SHA-256 hashing, and 4-char hint extraction.
- `auth.py` — Registration, login (with safe `next` URL validation and failed-login audit logging), logout, and `@login_required` / `@admin_required` decorators.
- `customer.py` — Customer dashboard, atomic box-code claiming with rate limiting, reward catalogue, atomic redemption, and personal redemption history.
- `admin.py` — Owner overview KPIs, batch generation and batch/code voiding, reward CRUD/stock management, redemption fulfillment/voiding, and full audit log.

## Data Model

The SQLite database consists of 7 tables:

1. **`users`** — Registered customers and the factory owner (`role`: `'customer' | 'admin'`).
2. **`batches`** — Manufacturing/shipment batches created by an admin (`quantity`, `expires_at`).
3. **`codes`** — One row per box, storing `code_hash` (unique SHA-256 digest), `code_hint`, `status` (`'unused' | 'claimed' | 'void'`), `claimed_by`, and `expires_at`.
4. **`points_ledger`** — Append-only ledger of every point credit/debit (`delta`, `reason`, `ref_type`, `ref_id`). Customer balance is `SUM(delta)`.
5. **`rewards`** — Redeemable catalogue items (`point_cost`, `stock`, `is_active`).
6. **`redemptions`** — Customer reward claims (`redemption_code`, `points_spent`, `status`: `'active' | 'fulfilled' | 'void'`).
7. **`audit_log`** — Security and operational trail (`user_id`, `action`, `success`, `detail`, `ip_address`, `created_at`).

### Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ batches : creates
    users ||--o{ codes : claims
    users ||--o{ points_ledger : has
    users ||--o{ redemptions : places
    users ||--o{ audit_log : triggers
    batches ||--|{ codes : contains
    rewards ||--o{ redemptions : fulfilled_as

    users {
        int id PK
        text username UK
        text email UK
        text password_hash
        text role
        int is_active
        text created_at
    }
    batches {
        int id PK
        text name
        int quantity
        text expires_at
        int created_by FK
        text created_at
    }
    codes {
        int id PK
        int batch_id FK
        text code_hash UK
        text code_hint
        text status
        int claimed_by FK
        text claimed_at
        text expires_at
    }
    points_ledger {
        int id PK
        int user_id FK
        int delta
        text reason
        text ref_type
        int ref_id
        text created_at
    }
    rewards {
        int id PK
        text name
        text description
        int point_cost
        int stock
        int is_active
    }
    redemptions {
        int id PK
        int user_id FK
        int reward_id FK
        int points_spent
        text redemption_code UK
        text status
        text created_at
        text fulfilled_at
    }
    audit_log {
        int id PK
        int user_id FK
        text action
        int success
        text detail
        text ip_address
        text created_at
    }
```

### Box Code Claim & Fraud-Check Flow

```mermaid
flowchart LR
    A[Customer submits box code] --> B{Rate limit exceeded?<br/>user or IP failures >= max}
    B -- Yes --> X1[Reject + flash lockout]
    B -- No --> C{12 alphanumeric chars<br/>after normalization?}
    C -- No --> L1[Log malformed attempt] --> X2[Reject]
    C -- Yes --> D[Compute SHA-256 hash]
    D --> E["Atomic UPDATE codes SET status='claimed'<br/>WHERE status='unused' AND expires_at > now"]
    E -- rowcount = 1 --> F[Insert +points in points_ledger<br/>Log success in audit_log]
    E -- rowcount = 0 --> G[Check claimed / void / unknown<br/>Log failure in audit_log]
```
