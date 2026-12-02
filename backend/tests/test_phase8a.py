"""Phase 8A tests: playbooks, tasks, follow-ups, consent gate, info requests, reporter self-service, leakage sentinel."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["AI_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-for-phase8a-only"

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.auth import create_user  # noqa: E402
from app.models import AuditLog, CaseEvent, User  # noqa: E402
import app.main as main_module  # noqa: E402


def _token(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestPhase8A(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [
            ("admin8a", "Admin123!", "admin"),
            ("handler8a", "Handler123!", "case_handler"),
            ("other8a", "Other123!", "case_handler"),
            ("viewer8a", "Viewer123!", "viewer"),
        ]:
            if not db.query(User).filter_by(username=u).first():
                create_user(db, u, p, role)
        db.close()
        cls.client = TestClient(main_module.app)
        cls.h_admin = {"Authorization": f"Bearer {_token(cls.client, 'admin8a', 'Admin123!')}"}
        cls.h_handler = {"Authorization": f"Bearer {_token(cls.client, 'handler8a', 'Handler123!')}"}
        cls.h_other = {"Authorization": f"Bearer {_token(cls.client, 'other8a', 'Other123!')}"}
        cls.h_viewer = {"Authorization": f"Bearer {_token(cls.client, 'viewer8a', 'Viewer123!')}"}

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def _create_report(self, contact: str = "safe8a@example.test", location: str = "Pune"):
        r = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "contact": contact,
            "location": location,
            "incident_date": "yesterday",
            "description": "He hit me and threatened to kill me yesterday at home.",
        })
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        claim = self.client.post(f"/api/reports/{data['id']}/claim", headers=self.h_handler)
        if claim.status_code == 409:
            staff = self.client.get("/api/staff", headers=self.h_admin).json()
            hid = next(u["id"] for u in staff if u["username"] == "handler8a")
            self.client.post(f"/api/reports/{data['id']}/assign", headers=self.h_admin, json={"user_id": hid, "reason": "Test setup"})
        else:
            self.assertEqual(claim.status_code, 200, claim.text)
        return data

    def test_01_playbook_tasks_and_followup_and_rbac(self):
        rep = self._create_report()
        rid = rep["id"]

        # First AI analysis auto-creates playbook tasks
        ai = self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self.h_handler)
        self.assertEqual(ai.status_code, 200, ai.text)

        tasks_res = self.client.get(f"/api/reports/{rid}/tasks", headers=self.h_handler)
        self.assertEqual(tasks_res.status_code, 200)
        tasks = tasks_res.json()
        self.assertGreaterEqual(len(tasks), 4)
        self.assertTrue(all(t["status"] == "todo" for t in tasks))

        # RBAC: viewer and non-owner handler blocked
        self.assertEqual(self.client.get(f"/api/reports/{rid}/tasks", headers=self.h_viewer).status_code, 403)
        self.assertEqual(self.client.get(f"/api/reports/{rid}/tasks", headers=self.h_other).status_code, 403)
        self.assertEqual(
            self.client.post(f"/api/reports/{rid}/tasks", json={"title": "Nope"}, headers=self.h_other).status_code,
            403,
        )

        # Add custom task & mark first task done
        sentinel_task = "SENTINEL_TASK_TITLE_XYZ"
        added = self.client.post(f"/api/reports/{rid}/tasks", json={"title": sentinel_task}, headers=self.h_handler)
        self.assertEqual(added.status_code, 200, added.text)
        tid = added.json()["id"]
        done = self.client.patch(f"/api/reports/{rid}/tasks/{tid}", json={"status": "done"}, headers=self.h_handler)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()["status"], "done")

        # Follow-up in the past -> appears in follow_up_due queue
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        fu = self.client.patch(f"/api/reports/{rid}/follow-up", json={"follow_up_at": past}, headers=self.h_handler)
        self.assertEqual(fu.status_code, 200)
        q = self.client.get("/api/reports?follow_up_due=true", headers=self.h_handler)
        self.assertEqual(q.status_code, 200)
        self.assertTrue(any(item["id"] == rid for item in q.json()["items"]))

    def test_02_police_consent_gate_and_imminent_override(self):
        rep = self._create_report()
        rid = rep["id"]

        # Blocked without granted police consent
        blocked = self.client.post(
            f"/api/reports/{rid}/referrals",
            json={"type": "police", "organization": "Local Police", "notes": "check"},
            headers=self.h_handler,
        )
        self.assertEqual(blocked.status_code, 409)

        # Imminent danger override with short reason -> 409
        short = self.client.post(
            f"/api/reports/{rid}/referrals",
            json={
                "type": "police",
                "organization": "Local Police",
                "imminent_danger_override": True,
                "override_reason": "short",
            },
            headers=self.h_handler,
        )
        self.assertEqual(short.status_code, 409)

        # Imminent danger override with valid reason -> 200
        ok_override = self.client.post(
            f"/api/reports/{rid}/referrals",
            json={
                "type": "police",
                "organization": "Local Police",
                "imminent_danger_override": True,
                "override_reason": "Reporter called in immediate physical danger.",
            },
            headers=self.h_handler,
        )
        self.assertEqual(ok_override.status_code, 200, ok_override.text)

        # Record granted police consent -> normal police referral succeeds
        sentinel_consent = "SENTINEL_CONSENT_NOTE_ABC"
        c_res = self.client.post(
            f"/api/reports/{rid}/consents",
            json={"scope": "police", "status": "granted", "note": sentinel_consent},
            headers=self.h_handler,
        )
        self.assertEqual(c_res.status_code, 200, c_res.text)
        ok_consent = self.client.post(
            f"/api/reports/{rid}/referrals",
            json={"type": "police", "organization": "Women Cell", "notes": "with consent"},
            headers=self.h_handler,
        )
        self.assertEqual(ok_consent.status_code, 200, ok_consent.text)

    def test_03_info_request_and_reporter_self_service_edit(self):
        rep = self._create_report(contact="", location="")
        rid = rep["id"]
        cid = rep["case_id"]
        pp = rep["passphrase"]

        # Run AI analysis first so we can verify stale=True after reporter edit
        ai = self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self.h_handler)
        self.assertEqual(ai.status_code, 200)
        self.assertFalse(ai.json()["stale"])

        # Staff sends info request
        sentinel_req_msg = "SENTINEL_INFO_REQ_MSG_999"
        ir = self.client.post(
            f"/api/reports/{rid}/info-requests",
            json={"requested_fields": ["location", "contact"], "message": sentinel_req_msg},
            headers=self.h_handler,
        )
        self.assertEqual(ir.status_code, 200, ir.text)

        # Staff message posted & first_response_at set
        msgs = self.client.get(f"/api/reports/{rid}/messages", headers=self.h_handler).json()
        self.assertTrue(any(sentinel_req_msg in m["body"] for m in msgs))
        detail_after_req = self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()
        self.assertIsNotNone(detail_after_req["first_response_at"])

        # Wrong passphrase -> neutral 404
        bad = self.client.get(f"/api/reports/by-case/{cid}/details?passphrase=wrong-words-here")
        self.assertEqual(bad.status_code, 404)

        # Valid passphrase -> sees open_info_requests
        det = self.client.get(f"/api/reports/by-case/{cid}/details?passphrase={pp}")
        self.assertEqual(det.status_code, 200, det.text)
        self.assertEqual(len(det.json()["open_info_requests"]), 1)

        # Reporter edits location + adds contact to previously anonymous report
        sentinel_loc = "SENTINEL_NEW_LOC_777"
        sentinel_contact = "SENTINEL_CONTACT_888@example.test"
        upd = self.client.patch(
            f"/api/reports/by-case/{cid}/details?passphrase={pp}",
            json={"location": sentinel_loc, "contact": sentinel_contact},
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        self.assertEqual(upd.json()["location"], sentinel_loc)
        self.assertEqual(upd.json()["contact"], sentinel_contact)
        self.assertEqual(len(upd.json()["open_info_requests"]), 0)

        # Revision recorded, reporter_updated=True, analysis stale=True
        revs = self.client.get(f"/api/reports/{rid}/revisions", headers=self.h_handler).json()
        self.assertEqual(len(revs), 1)
        self.assertIn("location", revs[0]["changed_fields"])
        self.assertIn("contact", revs[0]["changed_fields"])
        self.assertTrue(self.client.get(f"/api/reports/{rid}/ai-analysis", headers=self.h_handler).json()["stale"])
        self.assertTrue(self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()["reporter_updated"])

        # Cancel an open info request
        ir2 = self.client.post(
            f"/api/reports/{rid}/info-requests",
            json={"requested_fields": ["incident_date"], "message": "Exact date?"},
            headers=self.h_handler,
        ).json()
        cancelled = self.client.patch(
            f"/api/reports/{rid}/info-requests/{ir2['id']}",
            json={"status": "cancelled"},
            headers=self.h_handler,
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")

        # Close case -> reporter edit returns 409
        cl = self.client.patch(
            f"/api/reports/{rid}/status",
            json={"status": "closed", "closed_reason": "resolved_support_provided"},
            headers=self.h_handler,
        )
        self.assertEqual(cl.status_code, 200)
        closed_edit = self.client.patch(
            f"/api/reports/by-case/{cid}/details?passphrase={pp}",
            json={"location": "Should fail"},
        )
        self.assertEqual(closed_edit.status_code, 409)

    def test_04_leakage_sentinel_audit_and_events(self):
        db = SessionLocal()
        try:
            audits = " ".join(json.dumps(a.details or {}) for a in db.query(AuditLog).all())
            events = " ".join(json.dumps(e.meta or {}) for e in db.query(CaseEvent).all())
            combined = audits + " " + events
            for sentinel in [
                "SENTINEL_TASK_TITLE_XYZ",
                "SENTINEL_CONSENT_NOTE_ABC",
                "SENTINEL_INFO_REQ_MSG_999",
                "SENTINEL_NEW_LOC_777",
                "SENTINEL_CONTACT_888@example.test",
            ]:
                self.assertNotIn(sentinel, combined)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
