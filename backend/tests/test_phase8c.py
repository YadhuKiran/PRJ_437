"""Phase 8C tests: auto-assignment, tie-breaking, availability, DB inspector RBAC/masking/activity, seed_team."""
import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import patch

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["AI_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-for-phase8c-only"

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.assignment import pick_assignee  # noqa: E402
from app.auth import create_user  # noqa: E402
from app.database import Base, engine, SessionLocal  # noqa: E402
from app.models import CaseEvent, Report, User  # noqa: E402
from app.seed_team import SEED_HANDLERS, seed_team  # noqa: E402
import app.main as main_module  # noqa: E402


def _token(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestPhase8C(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [
            ("admin8c", "Admin123!", "admin"),
            ("handler8c_a", "Handler123!", "case_handler"),
            ("handler8c_b", "Handler123!", "case_handler"),
            ("inactive8c", "Handler123!", "case_handler"),
            ("viewer8c", "Viewer123!", "viewer"),
        ]:
            if not db.query(User).filter_by(username=u).first():
                usr = create_user(db, u, p, role)
                if u == "inactive8c":
                    usr.is_active = False
                    db.commit()
        db.close()
        cls.client = TestClient(main_module.app)
        cls.h_admin = {"Authorization": f"Bearer {_token(cls.client, 'admin8c', 'Admin123!')}"}
        cls.h_handler = {"Authorization": f"Bearer {_token(cls.client, 'handler8c_a', 'Handler123!')}"}
        cls.h_viewer = {"Authorization": f"Bearer {_token(cls.client, 'viewer8c', 'Viewer123!')}"}

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def test_01_pick_assignee_all_tie_breaks(self):
        self.assertEqual(pick_assignee([]), (None, "none"))

        t1 = datetime.datetime(2026, 12, 1, 10, 0)
        t2 = datetime.datetime(2026, 12, 1, 12, 0)

        # 1) Fewest open
        w, tb = pick_assignee([
            {"id": 1, "open_count": 5, "closed_count": 10, "last_assigned_at": t1},
            {"id": 2, "open_count": 2, "closed_count": 0, "last_assigned_at": t2},
        ])
        self.assertEqual((w["id"], tb), (2, "none"))

        # 2) Tie on open -> most closed
        w, tb = pick_assignee([
            {"id": 1, "open_count": 3, "closed_count": 2, "last_assigned_at": None},
            {"id": 2, "open_count": 3, "closed_count": 7, "last_assigned_at": t2},
        ])
        self.assertEqual((w["id"], tb), (2, "closed_count"))

        # 3) Tie on open & closed -> least recently assigned (None first)
        w, tb = pick_assignee([
            {"id": 1, "open_count": 3, "closed_count": 5, "last_assigned_at": t2},
            {"id": 2, "open_count": 3, "closed_count": 5, "last_assigned_at": None},
        ])
        self.assertEqual((w["id"], tb), (2, "last_assigned"))

        # 4) Tie on all -> lowest id
        w, tb = pick_assignee([
            {"id": 9, "open_count": 3, "closed_count": 5, "last_assigned_at": t1},
            {"id": 4, "open_count": 3, "closed_count": 5, "last_assigned_at": t1},
        ])
        self.assertEqual((w["id"], tb), (4, "id"))

    def test_02_sequential_submissions_assign_and_failure_safe(self):
        # Two consecutive submissions -> assigned to handler8c_a then handler8c_b (never admin, viewer, or inactive8c)
        r1 = self.client.post("/api/reports", json={"reporter_type": "victim", "description": "First auto-assigned report in test 02."})
        r2 = self.client.post("/api/reports", json={"reporter_type": "victim", "description": "Second auto-assigned report in test 02."})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        db = SessionLocal()
        try:
            rep1 = db.query(Report).filter_by(id=r1.json()["id"]).first()
            rep2 = db.query(Report).filter_by(id=r2.json()["id"]).first()
            self.assertIsNotNone(rep1.assigned_to)
            self.assertIsNotNone(rep2.assigned_to)
            self.assertNotEqual(rep1.assigned_to, rep2.assigned_to)
            ev = db.query(CaseEvent).filter_by(report_id=rep1.id, event_type="auto_assigned").first()
            self.assertIsNotNone(ev)
            self.assertEqual(ev.meta["rule"], "fewest_open_most_solved")
        finally:
            db.close()

        # Submission still succeeds even when auto_assign_report raises
        with patch("app.assignment.auto_assign_report", side_effect=RuntimeError("boom")):
            r3 = self.client.post("/api/reports", json={"reporter_type": "victim", "description": "Report when assignment throws an error."})
            self.assertEqual(r3.status_code, 200)

    def test_03_availability_toggle_preview_and_sweep(self):
        prev = self.client.get("/api/admin/assignment-preview", headers=self.h_admin)
        self.assertEqual(prev.status_code, 200)
        self.assertGreaterEqual(len(prev.json()["candidates"]), 1)

        # Toggle handler8c_b off-duty
        db = SessionLocal()
        hb = db.query(User).filter_by(username="handler8c_b").first()
        hb_id = hb.id
        db.close()

        togg = self.client.patch(f"/api/admin/staff/{hb_id}/availability", json={"is_available": False}, headers=self.h_admin)
        self.assertEqual(togg.status_code, 200)
        self.assertFalse(togg.json()["is_available"])

        prev2 = self.client.get("/api/admin/assignment-preview", headers=self.h_admin).json()
        self.assertFalse(any(c["id"] == hb_id for c in prev2["candidates"]))

        # Sweep unassigned cases
        sw = self.client.post("/api/admin/auto-assign-unassigned", headers=self.h_admin)
        self.assertEqual(sw.status_code, 200)
        self.assertEqual(sw.json()["remaining_unassigned"], 0)

    def test_04_db_inspector_rbac_hidden_columns_decrypt_and_activity(self):
        # Non-admin blocked
        self.assertEqual(self.client.get("/api/admin/db/tables", headers=self.h_handler).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/db/tables", headers=self.h_viewer).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/db/activity", headers=self.h_handler).status_code, 403)

        # Hidden columns masked
        u_tbl = self.client.get("/api/admin/db/table/users", headers=self.h_admin)
        self.assertEqual(u_tbl.status_code, 200)
        for row in u_tbl.json()["rows"]:
            self.assertEqual(row["password_hash"], "[hidden]")
            self.assertEqual(row["salt"], "[hidden]")

        r_tbl = self.client.get("/api/admin/db/table/reports", headers=self.h_admin)
        self.assertEqual(r_tbl.status_code, 200)
        for row in r_tbl.json()["rows"]:
            self.assertEqual(row["tracking_passphrase_hash"], "[hidden]")
            self.assertEqual(row["tracking_salt"], "[hidden]")

        # Decrypt disabled in production
        with patch("app.routers.db_inspector.is_production", return_value=True):
            dec_prod = self.client.get("/api/admin/db/table/reports?decrypt=true", headers=self.h_admin)
            self.assertEqual(dec_prod.status_code, 403)

        # Activity feed contains no free text
        sentinel_secret = "SECRET_INSPECTOR_SENTINEL_123"
        self.client.post("/api/reports", json={"reporter_type": "victim", "description": f"{sentinel_secret} occurred yesterday."})
        act = self.client.get("/api/admin/db/activity", headers=self.h_admin)
        self.assertEqual(act.status_code, 200)
        self.assertNotIn(sentinel_secret, json.dumps(act.json()))

    def test_05_seed_team_distribution_reset_and_prod_guard(self):
        with patch("app.seed_team.config.is_production", return_value=True):
            db = SessionLocal()
            try:
                with self.assertRaises(RuntimeError):
                    seed_team(db, "StrongDemoPass123!")
            finally:
                db.close()

        db = SessionLocal()
        try:
            summary = seed_team(db, "StrongDemoPass123!", reset=True)
            self.assertEqual(len(summary), 18)
            for row in summary:
                self.assertGreaterEqual(row["open"], 3)
                self.assertLessEqual(row["open"], 8)
                self.assertGreaterEqual(row["solved"], 2)
                self.assertLessEqual(row["solved"], 7)

            # Reset removes only seeded rows (admin8c still exists)
            from app.seed_team import _reset_seeded
            removed = _reset_seeded(db)
            self.assertGreaterEqual(removed, 150)
            self.assertIsNotNone(db.query(User).filter_by(username="admin8c").first())
            self.assertEqual(db.query(User).filter(User.username.in_(SEED_HANDLERS)).count(), 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
