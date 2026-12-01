"""End-to-end tests for the loyalty programme.

Run with:  python -m unittest discover -s tests -v
"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app import create_app
from db import get_db
from security import code_hint, generate_box_code, hash_code


class LoyaltyTestCase(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(self.db_path)
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SECRET_KEY": "test-secret",
                "ADMIN_USERNAME": "admin",
                "ADMIN_PASSWORD": "admin123",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    # ---------- helpers ----------
    def register(self, username="alice", email="alice@example.com"):
        return self.client.post(
            "/register",
            data={
                "username": username,
                "email": email,
                "password": "password123",
                "confirm": "password123",
            },
            follow_redirects=True,
        )

    def login(self, identity="alice", password="password123"):
        return self.client.post(
            "/login",
            data={"identity": identity, "password": password},
            follow_redirects=True,
        )

    def add_codes(self, quantity=1, expiry_days=30):
        codes = []
        expires = (datetime.now(timezone.utc) + timedelta(days=expiry_days)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO batches (name, quantity, expires_at, created_by) "
                "VALUES ('Test batch', ?, ?, "
                "(SELECT id FROM users WHERE role = 'admin' LIMIT 1))",
                (quantity, expires),
            )
            batch_id = cur.lastrowid
            for _ in range(quantity):
                code = generate_box_code()
                db.execute(
                    "INSERT INTO codes (batch_id, code_hash, code_hint, expires_at) "
                    "VALUES (?, ?, ?, ?)",
                    (batch_id, hash_code(code), code_hint(code), expires),
                )
                codes.append(code)
            db.commit()
        return codes

    def add_reward(self, name="Mug", cost=30, stock=5, active=1):
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO rewards (name, point_cost, stock, is_active) "
                "VALUES (?, ?, ?, ?)",
                (name, cost, stock, active),
            )
            db.commit()
            return cur.lastrowid

    def balance(self):
        with self.app.app_context():
            row = get_db().execute(
                "SELECT COALESCE(SUM(delta), 0) AS b FROM points_ledger"
            ).fetchone()
            return row["b"]

    # ---------- tests ----------
    def test_home_page_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"BoxRewards", response.data)

    def test_registration_and_login(self):
        self.assertIn(b"Account created", self.register().data)
        self.assertIn(b"Welcome back", self.login().data)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_duplicate_registration_is_rejected(self):
        self.register()
        response = self.register()
        self.assertIn(b"already registered", response.data)

    def test_wrong_password_is_rejected(self):
        self.register()
        response = self.login(password="wrong-password")
        self.assertIn(b"Invalid username", response.data)

    def test_claim_adds_points_and_marks_code_used(self):
        self.register()
        self.login()
        code = self.add_codes(1)[0]
        response = self.client.post("/claim", data={"code": code}, follow_redirects=True)
        self.assertIn(b"Code accepted", response.data)
        self.assertEqual(self.balance(), 10)
        with self.app.app_context():
            row = get_db().execute("SELECT status FROM codes").fetchone()
            self.assertEqual(row["status"], "claimed")

    def test_code_cannot_be_claimed_twice(self):
        self.register()
        self.login()
        code = self.add_codes(1)[0]
        self.client.post("/claim", data={"code": code})
        response = self.client.post(
            "/claim", data={"code": code}, follow_redirects=True
        )
        self.assertIn(b"already been claimed", response.data)
        self.assertEqual(self.balance(), 10)

    def test_code_cannot_be_shared_between_customers(self):
        self.register("alice", "alice@example.com")
        code = self.add_codes(1)[0]
        self.login()
        self.client.post("/claim", data={"code": code})
        self.client.get("/logout")
        self.register("bob", "bob@example.com")
        self.login("bob")
        response = self.client.post(
            "/claim", data={"code": code}, follow_redirects=True
        )
        self.assertIn(b"already been claimed", response.data)
        self.assertEqual(self.balance(), 10)

    def test_invalid_code_is_audited_without_points(self):
        self.register()
        self.login()
        response = self.client.post(
            "/claim", data={"code": "NOPE"}, follow_redirects=True
        )
        self.assertIn(b"does not look right", response.data)
        self.assertEqual(self.balance(), 0)
        with self.app.app_context():
            row = get_db().execute(
                "SELECT success, detail FROM audit_log WHERE action = 'claim'"
            ).fetchone()
            self.assertEqual(row["success"], 0)
            self.assertEqual(row["detail"], "malformed code")

    def test_expired_code_is_rejected(self):
        self.register()
        self.login()
        code = self.add_codes(1, expiry_days=-5)[0]
        response = self.client.post(
            "/claim", data={"code": code}, follow_redirects=True
        )
        self.assertIn(b"not valid", response.data)
        self.assertEqual(self.balance(), 0)

    def test_rate_limit_blocks_repeated_failures(self):
        self.register()
        self.login()
        message = b""
        for _ in range(6):
            response = self.client.post(
                "/claim", data={"code": "AAAA"}, follow_redirects=True
            )
            message = response.data
        self.assertIn(b"Too many failed attempts", message)

    def test_customer_cannot_open_admin_pages(self):
        self.register()
        self.login()
        response = self.client.get("/admin/", follow_redirects=True)
        self.assertIn(b"do not have permission", response.data)

    def test_admin_can_generate_batch_and_see_codes_once(self):
        self.login("admin", "admin123")
        response = self.client.post(
            "/admin/batches", data={"name": "New shipment", "quantity": 3}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Save these codes now", response.data)
        with self.app.app_context():
            count = get_db().execute("SELECT COUNT(*) AS n FROM codes").fetchone()["n"]
            self.assertEqual(count, 3)

    def test_redeem_deducts_points_and_stock(self):
        self.register()
        self.login()
        code = self.add_codes(1)[0]
        self.client.post("/claim", data={"code": code})
        reward_id = self.add_reward(cost=10, stock=2)
        response = self.client.post(
            "/redeem/{}".format(reward_id), follow_redirects=True
        )
        self.assertIn(b"Reward unlocked", response.data)
        self.assertEqual(self.balance(), 0)
        with self.app.app_context():
            reward = get_db().execute(
                "SELECT stock FROM rewards WHERE id = ?", (reward_id,)
            ).fetchone()
            self.assertEqual(reward["stock"], 1)
            redemption = get_db().execute(
                "SELECT redemption_code FROM redemptions"
            ).fetchone()
            self.assertTrue(redemption["redemption_code"].startswith("RDM-"))

    def test_redeem_with_insufficient_points_fails(self):
        self.register()
        self.login()
        reward_id = self.add_reward(cost=100, stock=2)
        response = self.client.post(
            "/redeem/{}".format(reward_id), follow_redirects=True
        )
        self.assertIn(b"not have enough points", response.data)
        self.assertEqual(self.balance(), 0)

    def test_hidden_reward_is_not_listed_to_customers(self):
        self.register()
        self.login()
        self.add_reward(name="Secret", cost=5, active=0)
        response = self.client.get("/rewards")
        self.assertNotIn(b"Secret", response.data)

    def test_admin_stats_reflect_claim(self):
        self.register()
        self.login()
        self.client.post("/claim", data={"code": self.add_codes(1)[0]})
        self.client.get("/logout")
        self.login("admin", "admin123")
        response = self.client.get("/admin/")
        self.assertIn(b"10", response.data)
        self.assertIn(b"1", response.data)

    def test_code_normalization_and_ledger_ref_id(self):
        self.register()
        self.login()
        code = self.add_codes(1)[0]
        formatted = code.lower().replace("-", " ")
        response = self.client.post(
            "/claim", data={"code": formatted}, follow_redirects=True
        )
        self.assertIn(b"Code accepted", response.data)
        with self.app.app_context():
            db = get_db()
            code_id = db.execute("SELECT id FROM codes").fetchone()["id"]
            ledger = db.execute("SELECT ref_type, ref_id FROM points_ledger").fetchone()
            self.assertEqual(ledger["ref_type"], "code")
            self.assertEqual(ledger["ref_id"], code_id)

    def test_admin_can_void_single_code(self):
        code = self.add_codes(1)[0]
        self.login("admin", "admin123")
        with self.app.app_context():
            code_id = get_db().execute("SELECT id FROM codes").fetchone()["id"]
        res = self.client.post(f"/admin/codes/{code_id}/void", follow_redirects=True)
        self.assertIn(b"marked as void", res.data)
        self.client.get("/logout")

        self.register()
        self.login()
        claim_res = self.client.post("/claim", data={"code": code}, follow_redirects=True)
        self.assertIn(b"no longer valid", claim_res.data)
        self.assertEqual(self.balance(), 0)

    def test_admin_can_void_unused_codes_in_batch(self):
        codes = self.add_codes(3)
        self.register()
        self.login()
        self.client.post("/claim", data={"code": codes[0]})
        self.client.get("/logout")

        self.login("admin", "admin123")
        with self.app.app_context():
            batch_id = get_db().execute("SELECT id FROM batches").fetchone()["id"]
        res = self.client.post(f"/admin/batches/{batch_id}/void", follow_redirects=True)
        self.assertIn(b"Voided 2 unused code(s)", res.data)
        with self.app.app_context():
            rows = get_db().execute("SELECT status FROM codes ORDER BY id").fetchall()
            self.assertEqual([r["status"] for r in rows], ["claimed", "void", "void"])

    def test_admin_can_fulfill_and_void_redemption(self):
        self.register()
        self.login()
        codes = self.add_codes(2)
        for c in codes:
            self.client.post("/claim", data={"code": c})
        reward_id = self.add_reward(name="Mug", cost=10, stock=3)
        self.client.post(f"/redeem/{reward_id}")
        self.client.post(f"/redeem/{reward_id}")
        self.assertEqual(self.balance(), 0)
        self.client.get("/logout")

        self.login("admin", "admin123")
        with self.app.app_context():
            ids = [
                r["id"]
                for r in get_db().execute("SELECT id FROM redemptions ORDER BY id").fetchall()
            ]
        res1 = self.client.post(f"/admin/redemptions/{ids[0]}/fulfill", follow_redirects=True)
        self.assertIn(b"fulfilled", res1.data)

        res2 = self.client.post(f"/admin/redemptions/{ids[1]}/void", follow_redirects=True)
        self.assertIn(b"points refunded", res2.data)
        self.assertEqual(self.balance(), 10)
        with self.app.app_context():
            stock = get_db().execute(
                "SELECT stock FROM rewards WHERE id = ?", (reward_id,)
            ).fetchone()["stock"]
            self.assertEqual(stock, 2)

        search_res = self.client.get("/admin/redemptions?q=alice")
        self.assertEqual(search_res.status_code, 200)
        self.assertIn(b"RDM-", search_res.data)

    def test_open_redirect_is_blocked_on_login(self):
        self.register()
        res = self.client.post(
            "/login?next=https://evil.example/steal",
            data={"identity": "alice", "password": "password123"},
        )
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/dashboard"))

    def test_csrf_blocks_missing_token_when_enabled(self):
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(db_path)
        try:
            csrf_app = create_app(
                {
                    "TESTING": True,
                    "DATABASE": db_path,
                    "SECRET_KEY": "csrf-test",
                    "WTF_CSRF_ENABLED": True,
                }
            )
            client = csrf_app.test_client()
            resp = client.post(
                "/register",
                data={
                    "username": "mallory",
                    "email": "mallory@example.com",
                    "password": "password123",
                    "confirm": "password123",
                },
            )
            self.assertEqual(resp.status_code, 403)
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)


if __name__ == "__main__":
    unittest.main()
