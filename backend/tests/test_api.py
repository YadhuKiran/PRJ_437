"""API tests: AI endpoints RBAC, status workflow, pagination, password change.

Run: python -m unittest discover -s tests -v  (from backend/)
Uses a temp SQLite file so the real dev DB is untouched. AI_PROVIDER is
forced to mock-equivalent offline path (no network, no key needed).
"""
import os
import tempfile
import unittest

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["AI_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-for-unit-tests-only"

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.auth import create_user  # noqa: E402
import app.main as main_module  # noqa: E402

DEMO = ("He hit me yesterday and threatened to kill me. "
        "He keeps checking my phone and follows me.")


def _auth(username, password):
    c = TestClient(main_module.app)
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [("admin", "Admin123!", "admin"),
                           ("handler", "Handler123!", "case_handler"),
                           ("viewer", "Viewer123!", "viewer")]:
            usr = db.query(__import__("app.models", fromlist=["User"]).User).filter_by(username=u).first()
            if not usr:
                usr = create_user(db, u, p, role)
            if role == "case_handler":
                usr.is_available = False
        db.commit()
        db.close()
        cls.client = TestClient(main_module.app)
        # One case to exercise AI + status + override flows.
        r = cls.client.post("/api/reports", json={
            "reporter_type": "victim", "contact": "safe-contact@example.test", "location": "Test City",
            "incident_date": "yesterday",
            "description": DEMO + " Extra context to keep this report unique for tests."})
        assert r.status_code == 200, r.text
        cls.report_id = r.json()["id"]
        cls.case_id = r.json()["case_id"]
        claim = cls.client.post(
            f"/api/reports/{cls.report_id}/claim",
            headers={"Authorization": f"Bearer {_auth('handler', 'Handler123!')}"},
        )
        if claim.status_code == 409:
            # Auto-assigned on submit; ensure it's assigned to 'handler'
            staff = cls.client.get("/api/staff", headers={"Authorization": f"Bearer {_auth('admin', 'Admin123!')}"}).json()
            hid = next(u["id"] for u in staff if u["username"] == "handler")
            cls.client.post(
                f"/api/reports/{cls.report_id}/assign",
                headers={"Authorization": f"Bearer {_auth('admin', 'Admin123!')}"},
                json={"user_id": hid, "reason": "Test setup assignment"},
            )
        else:
            assert claim.status_code == 200, claim.text

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def _h(self, role):
        pw = {"admin": "Admin123!", "handler": "Handler123!", "viewer": "Viewer123!"}[role]
        user = {"admin": "admin", "handler": "handler", "viewer": "viewer"}[role]
        return {"Authorization": f"Bearer {_auth(user, pw)}"}

    def test_01_health_reports_jev_defaults(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("ai_provider", body)

    def test_02_submit_and_track(self):
        r = self.client.post("/api/reports", json={
            "reporter_type": "anonymous", "description": "Need general info about support options please."})
        self.assertEqual(r.status_code, 200)
        cid = r.json()["case_id"]
        pp = r.json()["passphrase"]
        self.assertEqual(len(pp.split("-")), 3)
        # Missing or wrong passphrase must return 404 (never leak Case ID existence)
        self.assertEqual(self.client.get(f"/api/reports/by-case/{cid}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/reports/by-case/{cid}?passphrase=wrong-pass-phrase").status_code, 404)
        # Valid Case ID + passphrase returns status
        t = self.client.get(f"/api/reports/by-case/{cid}?passphrase={pp}")
        self.assertEqual(t.status_code, 200)
        self.assertEqual(t.json()["status"], "new")

    def test_03_ai_generate_rbac(self):
        # handler can generate
        r = self.client.post(f"/api/reports/{self.report_id}/ai-analysis",
                             headers=self._h("handler"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["risk_level"], "HIGH")
        # viewer is blocked from generating
        v = self.client.post(f"/api/reports/{self.report_id}/ai-analysis",
                             headers=self._h("viewer"))
        self.assertEqual(v.status_code, 403)
        # no token -> 401/403
        anon = self.client.post(f"/api/reports/{self.report_id}/ai-analysis")
        self.assertIn(anon.status_code, (401, 403))
        # viewer CAN read
        g = self.client.get(f"/api/reports/{self.report_id}/ai-analysis",
                            headers=self._h("viewer"))
        self.assertEqual(g.status_code, 200)

    def test_03_report_details_rbac(self):
        path = f"/api/reports/{self.report_id}"

        anonymous = self.client.get(path)
        self.assertIn(anonymous.status_code, (401, 403))

        viewer = self.client.get(path, headers=self._h("viewer"))
        self.assertEqual(viewer.status_code, 200)
        self.assertNotIn("description", viewer.json())
        self.assertNotIn("contact", viewer.json())

        for role in ("handler", "admin"):
            with self.subTest(role=role):
                response = self.client.get(path, headers=self._h(role))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["description"],
                                 DEMO + " Extra context to keep this report unique for tests.")
                self.assertEqual(response.json()["contact"], "safe-contact@example.test")

    def test_04_override_rbac(self):
        r = self.client.post(f"/api/reports/{self.report_id}/override-risk",
                             headers=self._h("handler"),
                             json={"human_override": "MEDIUM",
                                   "reason": "Verified test override reason"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["human_override"], "MEDIUM")
        v = self.client.post(f"/api/reports/{self.report_id}/override-risk",
                             headers=self._h("viewer"),
                             json={"human_override": "LOW", "reason": "viewer attempt reason"})
        self.assertEqual(v.status_code, 403)

    def test_05_status_workflow(self):
        # handler moves forward new -> under_review
        r = self.client.patch(f"/api/reports/{self.report_id}/status",
                              headers=self._h("handler"),
                              json={"status": "under_review"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "under_review")
        # handler cannot move backward
        b = self.client.patch(f"/api/reports/{self.report_id}/status",
                              headers=self._h("handler"),
                              json={"status": "new"})
        self.assertEqual(b.status_code, 403)
        # admin can reopen / close any direction (closing requires closed_reason)
        a = self.client.patch(f"/api/reports/{self.report_id}/status",
                              headers=self._h("admin"),
                              json={"status": "closed", "closed_reason": "resolved_support_provided"})
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json()["status"], "closed")
        # invalid status rejected
        bad = self.client.patch(f"/api/reports/{self.report_id}/status",
                                headers=self._h("admin"),
                                json={"status": "archived"})
        self.assertEqual(bad.status_code, 400)

    def test_06_pagination_shape(self):
        r = self.client.get("/api/reports?page=1&page_size=5", headers=self._h("handler"))
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("items", body)
        self.assertIn("total", body)
        self.assertIn("pages", body)
        self.assertLessEqual(len(body["items"]), 5)

    def test_07_password_change(self):
        # wrong current password fails
        bad = self.client.post("/api/auth/change-password", headers=self._h("viewer"),
                               json={"old_password": "wrong!", "new_password": "NewPass123!"})
        self.assertEqual(bad.status_code, 400)
        # too-short new password fails
        short = self.client.post("/api/auth/change-password", headers=self._h("viewer"),
                                 json={"old_password": "Viewer123!", "new_password": "short"})
        self.assertEqual(short.status_code, 400)

    def test_08_ai_status_endpoint(self):
        r = self.client.get("/api/ai/status", headers=self._h("viewer"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("jev_configured", r.json())

    def test_09_audit_never_leaks_narrative_or_contact(self):
        import json

        narrative_sentinel = "UNIQUE_NARRATIVE_SENTINEL_9911_DO_NOT_LOG"
        contact_sentinel = "unique-victim-contact-9911@example.test"
        override_reason = "Handler reviewed case context"

        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "contact": contact_sentinel,
            "location": "Sentinel City",
            "incident_date": "yesterday",
            "description": f"He threatened to kill me. {narrative_sentinel}",
        })
        self.assertEqual(sub.status_code, 200, sub.text)
        rid = sub.json()["id"]
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._h("handler")).status_code, 200)

        # Exercise every report/AI/status route that writes audit entries.
        self.assertEqual(self.client.get("/api/reports", headers=self._h("handler")).status_code, 200)
        self.assertEqual(self.client.get(f"/api/reports/{rid}", headers=self._h("handler")).status_code, 200)
        self.assertEqual(self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self._h("handler")).status_code, 200)
        self.assertEqual(self.client.get(f"/api/reports/{rid}/ai-analysis", headers=self._h("viewer")).status_code, 200)
        self.assertEqual(
            self.client.post(
                f"/api/reports/{rid}/override-risk",
                headers=self._h("handler"),
                json={"human_override": "HIGH", "reason": override_reason},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/reports/{rid}/status",
                headers=self._h("handler"),
                json={"status": "under_review"},
            ).status_code,
            200,
        )

        audit_res = self.client.get("/api/audit", headers=self._h("admin"))
        self.assertEqual(audit_res.status_code, 200)
        serialized = json.dumps(audit_res.json())
        self.assertNotIn(narrative_sentinel, serialized)
        self.assertNotIn(contact_sentinel, serialized)

        submitted_events = [
            e for e in audit_res.json()
            if e["action"] == "report_submitted" and e["report_id"] == rid
        ]
        self.assertEqual(len(submitted_events), 1)
        self.assertIn("desc_chars", submitted_events[0]["details"])

    def test_10_client_ip_helper_xff_trust(self):
        from types import SimpleNamespace
        from app import config as app_config
        from app.rate_limit import get_client_ip

        def _req(xff: str | None, host: str = "10.0.0.5"):
            headers = {"x-forwarded-for": xff} if xff is not None else {}
            return SimpleNamespace(headers=headers, client=SimpleNamespace(host=host))

        orig_trust = app_config.TRUST_PROXY
        orig_hops = app_config.TRUSTED_PROXY_HOPS
        try:
            # Untrusted: ignore spoofed X-Forwarded-For completely
            app_config.TRUST_PROXY = False
            self.assertEqual(get_client_ip(_req("1.2.3.4, 5.6.7.8")), "10.0.0.5")

            # Trusted (1 proxy hop): take rightmost proxy-added IP, not spoofed leftmost
            app_config.TRUST_PROXY = True
            app_config.TRUSTED_PROXY_HOPS = 1
            self.assertEqual(get_client_ip(_req("9.9.9.9, 203.0.113.42")), "203.0.113.42")
            self.assertEqual(get_client_ip(_req(None)), "10.0.0.5")

            # Trusted (2 proxy hops): take 2nd from right
            app_config.TRUSTED_PROXY_HOPS = 2
            self.assertEqual(get_client_ip(_req("9.9.9.9, 203.0.113.42, 10.0.0.1")), "203.0.113.42")
        finally:
            app_config.TRUST_PROXY = orig_trust
            app_config.TRUSTED_PROXY_HOPS = orig_hops

    def test_11_login_rate_limit_and_timed_lockout(self):
        from unittest.mock import patch
        from app import config as app_config
        from app import rate_limit

        rate_limit.clear_login_limits()
        orig_trust = app_config.TRUST_PROXY
        orig_hops = app_config.TRUSTED_PROXY_HOPS
        app_config.TRUST_PROXY = True
        app_config.TRUSTED_PROXY_HOPS = 1
        now = [1000.0]
        try:
            with patch("app.rate_limit.time.monotonic", side_effect=lambda: now[0]):
                # 5 failed logins from attacker IP -> 401; 6th -> 429 timed lockout
                for _ in range(5):
                    res = self.client.post(
                        "/api/auth/login",
                        headers={"X-Forwarded-For": "198.51.100.10"},
                        json={"username": "handler", "password": "WrongPassword!"},
                    )
                    self.assertEqual(res.status_code, 401)
                locked = self.client.post(
                    "/api/auth/login",
                    headers={"X-Forwarded-For": "198.51.100.10"},
                    json={"username": "handler", "password": "Handler123!"},
                )
                self.assertEqual(locked.status_code, 429)

                # Different IP can still log in (lockout cannot DoS real admin/handler globally)
                other_ip = self.client.post(
                    "/api/auth/login",
                    headers={"X-Forwarded-For": "203.0.113.99"},
                    json={"username": "handler", "password": "Handler123!"},
                )
                self.assertEqual(other_ip.status_code, 200)

                # After timed lockout expires, original IP can log in again
                now[0] += rate_limit.LOGIN_LOCKOUT_S + 1.0
                unlocked = self.client.post(
                    "/api/auth/login",
                    headers={"X-Forwarded-For": "198.51.100.10"},
                    json={"username": "handler", "password": "Handler123!"},
                )
                self.assertEqual(unlocked.status_code, 200)
        finally:
            rate_limit.clear_login_limits()
            app_config.TRUST_PROXY = orig_trust
            app_config.TRUSTED_PROXY_HOPS = orig_hops

    def test_12_production_guards(self):
        from unittest.mock import patch
        from app.config import validate_prod_config
        from app.seed import run_seed

        # 1) seed refuses to run in production
        with patch.dict(os.environ, {"ENV": "production"}):
            with self.assertRaises(RuntimeError):
                run_seed()

        # 2) validate_prod_config refuses default/short JWT_SECRET
        with patch.dict(os.environ, {"ENV": "production", "JWT_SECRET": "dev-only-secret-change-me", "SEED_DEMO": ""}):
            with self.assertRaises(RuntimeError):
                validate_prod_config()

        # 3) validate_prod_config refuses SEED_DEMO=1
        strong_secret = "a" * 32
        with patch.dict(os.environ, {"ENV": "production", "JWT_SECRET": strong_secret, "SEED_DEMO": "1"}):
            with self.assertRaises(RuntimeError):
                validate_prod_config()

        # 4) validate_prod_config refuses missing FIELD_ENCRYPTION_KEY
        with patch.dict(os.environ, {"ENV": "production", "JWT_SECRET": strong_secret, "SEED_DEMO": "", "FIELD_ENCRYPTION_KEY": ""}):
            with self.assertRaises(RuntimeError):
                validate_prod_config(None)

        # 5) validate_prod_config refuses default seeded credentials in DB
        from cryptography.fernet import Fernet

        fkey = Fernet.generate_key().decode("ascii")
        db = SessionLocal()
        try:
            with patch.dict(os.environ, {"ENV": "production", "JWT_SECRET": strong_secret, "SEED_DEMO": "", "FIELD_ENCRYPTION_KEY": fkey}):
                with self.assertRaises(RuntimeError):
                    validate_prod_config(db)
                # Without DB check (or if no default users exist), strong secret + valid Fernet key passes
                validate_prod_config(None)
        finally:
            db.close()

    def test_13_fernet_field_encryption(self):
        from unittest.mock import patch
        from cryptography.fernet import Fernet
        from sqlalchemy import text

        fkey = Fernet.generate_key().decode("ascii")
        secret_narrative = "He threatened me with a knife at home yesterday."
        secret_contact = "victim-encrypted@example.test"

        with patch.dict(os.environ, {"FIELD_ENCRYPTION_KEY": fkey}):
            sub = self.client.post("/api/reports", json={
                "reporter_type": "victim",
                "contact": secret_contact,
                "location": "Encrypted City",
                "incident_date": "today",
                "description": secret_narrative,
            })
            self.assertEqual(sub.status_code, 200, sub.text)
            rid = sub.json()["id"]
            self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._h("handler")).status_code, 200)

            # Raw DB row must be encrypted (not plaintext)
            db = SessionLocal()
            try:
                raw = db.execute(
                    text("SELECT description, contact FROM reports WHERE id = :id"),
                    {"id": rid},
                ).fetchone()
                self.assertIsNotNone(raw)
                self.assertTrue(raw[0].startswith("fernet:"))
                self.assertTrue(raw[1].startswith("fernet:"))
                self.assertNotIn(secret_narrative, raw[0])
                self.assertNotIn(secret_contact, raw[1])
            finally:
                db.close()

            # API read must transparently decrypt for authorized handler
            detail = self.client.get(f"/api/reports/{rid}", headers=self._h("handler"))
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()["description"], secret_narrative)
            self.assertEqual(detail.json()["contact"], secret_contact)

            # Legacy plaintext row must still be readable when FIELD_ENCRYPTION_KEY is set
            legacy_desc = "Legacy unencrypted narrative still readable."
            legacy_contact = "legacy@example.test"
            db = SessionLocal()
            try:
                db.execute(
                    text(
                        "INSERT INTO reports (case_id, reporter_type, contact, location, incident_date, description, status) "
                        "VALUES ('SR-99901', 'victim', :c, 'Old City', 'last week', :d, 'new')"
                    ),
                    {"c": legacy_contact, "d": legacy_desc},
                )
                db.commit()
                legacy_id = db.execute(
                    text("SELECT id FROM reports WHERE case_id = 'SR-99901'")
                ).scalar()
            finally:
                db.close()

            legacy_res = self.client.get(f"/api/reports/{legacy_id}", headers=self._h("admin"))
            self.assertEqual(legacy_res.status_code, 200)
            self.assertEqual(legacy_res.json()["description"], legacy_desc)
            self.assertEqual(legacy_res.json()["contact"], legacy_contact)

            # Clean up encrypted/legacy test rows so subsequent tests without FIELD_ENCRYPTION_KEY stay isolated
            db = SessionLocal()
            try:
                db.execute(text("DELETE FROM reports WHERE id IN (:a, :b)"), {"a": rid, "b": legacy_id})
                db.commit()
            finally:
                db.close()

    def test_14_database_sqlite_fallback_logs_warning(self):
        from unittest.mock import patch
        from app.database import build_engine

        with patch.dict(os.environ, {"DATABASE_URL": "invalid://bad-url"}):
            with self.assertLogs("safereport.database", level="WARNING") as cm:
                eng = build_engine("invalid://bad-url")
            self.assertEqual(eng.url.get_backend_name(), "sqlite")
            self.assertTrue(any("falling back to local SQLite" in m for m in cm.output))

    def test_15_safe_contact_preferences(self):
        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "contact": "safe-pref@example.test",
            "safe_to_call": False,
            "safe_to_text": True,
            "safe_to_email": True,
            "best_time": "Weekdays 10am-2pm",
            "description": "He follows me after work and checks my phone.",
        })
        self.assertEqual(sub.status_code, 200, sub.text)
        rid = sub.json()["id"]
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._h("handler")).status_code, 200)

        handler_res = self.client.get(f"/api/reports/{rid}", headers=self._h("handler"))
        self.assertEqual(handler_res.status_code, 200)
        body = handler_res.json()
        self.assertFalse(body["safe_to_call"])
        self.assertTrue(body["safe_to_text"])
        self.assertTrue(body["safe_to_email"])
        self.assertEqual(body["best_time"], "Weekdays 10am-2pm")

        viewer_res = self.client.get(f"/api/reports/{rid}", headers=self._h("viewer"))
        self.assertEqual(viewer_res.status_code, 200)
        self.assertNotIn("safe_to_text", viewer_res.json())
        self.assertNotIn("best_time", viewer_res.json())

        anon = self.client.post("/api/reports", json={
            "reporter_type": "anonymous",
            "contact": "ignored@example.test",
            "safe_to_call": True,
            "best_time": "Anytime",
            "description": "Anonymous report should strip contact and preferences.",
        })
        self.assertEqual(anon.status_code, 200)
        anon_detail = self.client.get(f"/api/reports/{anon.json()['id']}", headers=self._h("admin")).json()
        self.assertEqual(anon_detail["contact"], "")
        self.assertFalse(anon_detail["safe_to_call"])
        self.assertEqual(anon_detail["best_time"], "")

    def test_16_withdraw_report_and_admin_reset_and_retention(self):
        import datetime
        from app.models import Report
        from app.retention import purge_expired_closed_reports

        # 1) Withdraw via Case ID + passphrase
        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "contact": "withdraw@example.test",
            "description": "Report to be withdrawn by the reporter.",
        })
        self.assertEqual(sub.status_code, 200)
        cid = sub.json()["case_id"]
        pp = sub.json()["passphrase"]
        rid = sub.json()["id"]

        bad_w = self.client.post(f"/api/reports/by-case/{cid}/withdraw", json={"passphrase": "wrong-one-two"})
        self.assertEqual(bad_w.status_code, 404)

        ok_w = self.client.post(f"/api/reports/by-case/{cid}/withdraw", json={"passphrase": pp})
        self.assertEqual(ok_w.status_code, 200)
        self.assertEqual(ok_w.json()["status"], "closed")
        detail = self.client.get(f"/api/reports/{rid}", headers=self._h("admin")).json()
        self.assertEqual(detail["description"], "[withdrawn by reporter]")
        self.assertEqual(detail["contact"], "")

        # 2) Admin password reset (viewer blocked, admin succeeds)
        v_reset = self.client.post("/api/auth/admin/reset-password", headers=self._h("viewer"),
                                   json={"username": "viewer", "new_password": "ResetPass123!"})
        self.assertEqual(v_reset.status_code, 403)
        a_reset = self.client.post("/api/auth/admin/reset-password", headers=self._h("admin"),
                                   json={"username": "viewer", "new_password": "ResetPass123!"})
        self.assertEqual(a_reset.status_code, 200)
        # Restore original viewer password so other tests remain consistent
        self.assertEqual(
            self.client.post("/api/auth/admin/reset-password", headers=self._h("admin"),
                             json={"username": "viewer", "new_password": "Viewer123!"}).status_code,
            200,
        )

        # 3) Retention purge deletes closed reports older than N days
        db = SessionLocal()
        try:
            rep = db.query(Report).filter(Report.id == rid).first()
            rep.created_at = datetime.datetime.utcnow() - datetime.timedelta(days=120)
            db.commit()
            deleted = purge_expired_closed_reports(db, retention_days=90)
            self.assertGreaterEqual(deleted, 1)
            self.assertIsNone(db.query(Report).filter(Report.id == rid).first())
        finally:
            db.close()

    def test_17_ai_fallback_chain_and_india_resources(self):
        from unittest.mock import patch

        # 1) India resources present
        res = self.client.get("/api/resources")
        self.assertEqual(res.status_code, 200)
        text_blob = str(res.json())
        self.assertIn("112", text_blob)
        self.assertIn("181", text_blob)
        self.assertIn("1091", text_blob)

        # 2) Provider failure falls back to MockProvider, then UNAVAILABLE if both fail
        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "description": "He hit me yesterday and threatened to kill me. He keeps checking my phone and follows me.",
        })
        rid = sub.json()["id"]
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._h("handler")).status_code, 200)

        class _BoomProvider:
            def analyze(self, _text):
                raise RuntimeError("provider down")

        with patch("app.routers.ai_analysis.get_provider", return_value=_BoomProvider()):
            fb = self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self._h("handler"))
            self.assertEqual(fb.status_code, 200)
            self.assertEqual(fb.json()["risk_level"], "HIGH")

            with patch("app.routers.ai_analysis.fallback_analysis", side_effect=RuntimeError("fallback down")):
                unavail = self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self._h("handler"))
                self.assertEqual(unavail.status_code, 200)
                self.assertEqual(unavail.json()["risk_level"], "UNAVAILABLE")
                self.assertFalse(unavail.json()["ai_available"])

    def test_18_complete_rbac_and_pagination_edges(self):
        # Audit endpoint: admin only
        self.assertEqual(self.client.get("/api/audit", headers=self._h("viewer")).status_code, 403)
        self.assertEqual(self.client.get("/api/audit", headers=self._h("handler")).status_code, 403)
        self.assertEqual(self.client.get("/api/audit", headers=self._h("admin")).status_code, 200)

        # Create-staff endpoint: admin only
        self.assertEqual(
            self.client.post("/api/auth/create-staff", headers=self._h("handler"),
                             json={"username": "newbie", "password": "Password123!", "role": "viewer"}).status_code,
            403,
        )

        # Purge-expired endpoint: admin only
        self.assertEqual(self.client.post("/api/reports/admin/purge-expired", headers=self._h("handler")).status_code, 403)
        self.assertEqual(self.client.post("/api/reports/admin/purge-expired", headers=self._h("admin")).status_code, 200)

        # AI verify endpoint: viewer blocked
        self.assertEqual(self.client.post("/api/ai/verify", headers=self._h("viewer"), json={}).status_code, 403)

        # Pagination edge: out-of-range page clamps to total pages
        pg = self.client.get("/api/reports?page=999&page_size=5", headers=self._h("handler"))
        self.assertEqual(pg.status_code, 200)
        self.assertEqual(pg.json()["page"], pg.json()["pages"])


if __name__ == "__main__":
    unittest.main()
