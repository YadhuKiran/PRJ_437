"""Phase 9A tests: message triage, priority scoring, linked-case suggestions, decision trace, support cards, leakage."""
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
os.environ["JWT_SECRET"] = "test-secret-for-phase9a-only"

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.ai.message_triage import triage_message  # noqa: E402
from app.auth import create_user  # noqa: E402
from app.database import Base, engine, SessionLocal  # noqa: E402
from app.models import AuditLog, CaseEvent, User  # noqa: E402
from app.priority import priority_score  # noqa: E402
import app.main as main_module  # noqa: E402


def _token(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestPhase9A(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.routers import reports as reports_router
        reports_router._RATE.clear()
        reports_router._MSG_RATE.clear()
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [
            ("admin9a", "Admin123!", "admin"),
            ("handler9a", "Handler123!", "case_handler"),
            ("other9a", "Other123!", "case_handler"),
            ("viewer9a", "Viewer123!", "viewer"),
        ]:
            usr = db.query(User).filter_by(username=u).first()
            if not usr:
                usr = create_user(db, u, p, role)
            if u == "other9a":
                usr.is_available = False
        db.commit()
        db.close()
        cls.client = TestClient(main_module.app)
        cls.h_admin = {"Authorization": f"Bearer {_token(cls.client, 'admin9a', 'Admin123!')}"}
        cls.h_handler = {"Authorization": f"Bearer {_token(cls.client, 'handler9a', 'Handler123!')}"}
        cls.h_other = {"Authorization": f"Bearer {_token(cls.client, 'other9a', 'Other123!')}"}
        cls.h_viewer = {"Authorization": f"Bearer {_token(cls.client, 'viewer9a', 'Viewer123!')}"}

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def test_01_message_triage_live_offline_negation_hinglish(self):
        # Offline Hinglish urgent
        tr1 = triage_message("Woh aaj chaku lekar aaya aur dhamki di.")
        self.assertEqual(tr1["triage_source"], "offline")
        self.assertEqual(tr1["triage_urgency"], "urgent_safety")
        self.assertGreaterEqual(tr1["triage_flags"]["new_danger_mentioned"], 0.6)

        # Offline negation -> not urgent
        tr2 = triage_message("No weapon and he never threatened me, just checking status.")
        self.assertEqual(tr2["triage_source"], "offline")
        self.assertNotEqual(tr2["triage_urgency"], "urgent_safety")

        # Live mocked -> redacts PII before calling Jev
        captured = []

        def fake_post(state, questions, timeout=10):
            captured.append(state)
            return {
                "answers": {
                    "new_danger_mentioned": {"noul": 0.9, "confidence": 0.92},
                    "wants_to_stop_or_withdraw": {"noul": 0.05, "confidence": 0.9},
                    "message_urgency": {"choice": "urgent_safety", "confidence": 0.91},
                }
            }

        with patch("app.ai.message_triage.jev_credentials", return_value=("k", "https://example.test")), \
             patch("app.ai.message_triage._post_jev", side_effect=fake_post):
            tr3 = triage_message("Call 9876543210; he has a knife outside!")
        self.assertEqual(tr3["triage_source"], "live")
        self.assertEqual(tr3["triage_urgency"], "urgent_safety")
        self.assertNotIn("9876543210", captured[0])
        self.assertIn("[PHONE]", captured[0])

    def test_02_message_attention_flag_set_and_clear(self):
        sub = self.client.post("/api/reports", json={"reporter_type": "victim", "description": "Initial report for message attention test."}).json()
        rid, cid, pp = sub["id"], sub["case_id"], sub["passphrase"]

        sentinel = "SENTINEL_URGENT_MSG_9A"
        m = self.client.post(f"/api/reports/by-case/{cid}/messages?passphrase={pp}", json={"body": f"{sentinel}: he has a knife outside!"})
        self.assertEqual(m.status_code, 200)

        det = self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()
        self.assertTrue(det["message_attention"])

        # Acknowledge clears flag
        ack = self.client.post(f"/api/reports/{rid}/acknowledge-messages", headers=self.h_handler)
        self.assertEqual(ack.status_code, 200)
        self.assertFalse(ack.json()["message_attention"])

        # Another urgent message sets it again, staff reply clears it
        self.client.post(f"/api/reports/by-case/{cid}/messages?passphrase={pp}", json={"body": "He threatened to kill me today!"})
        self.assertTrue(self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()["message_attention"])
        self.client.post(f"/api/reports/{rid}/messages", json={"body": "We are here to help."}, headers=self.h_handler)
        self.assertFalse(self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()["message_attention"])

    def test_03_priority_components_and_sort_ordering(self):
        now = datetime.datetime(2026, 12, 2, 12, 0, 0)
        high_p = priority_score({
            "risk_score": 90, "jev_urgency": "critical", "status": "new",
            "is_overdue": True, "attention_flag": True, "reporter_updated": True,
        }, now=now)
        low_p = priority_score({
            "risk_score": 15, "jev_urgency": "low", "status": "new",
            "is_overdue": False, "attention_flag": False, "reporter_updated": False,
        }, now=now)
        self.assertGreater(high_p["score"], low_p["score"])
        self.assertEqual(high_p["score"], 96.0)
        self.assertEqual(len(high_p["components"]), 5)

        listed = self.client.get("/api/reports?sort=priority", headers=self.h_handler)
        self.assertEqual(listed.status_code, 200)
        items = listed.json()["items"]
        self.assertGreaterEqual(len(items), 1)
        self.assertIn("priority_score", items[0])
        self.assertIn("priority_reasons", items[0])
        scores = [it["priority_score"] for it in items]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_04_linked_cases_structured_only_payload_rbac_and_trace(self):
        r1 = self.client.post("/api/reports", json={
            "reporter_type": "victim", "location": "Pune",
            "description": "Yesterday my husband hit me repeatedly with a knife in Pune. SECRET_NAME_A",
        }).json()
        self.assertEqual(self.client.post(f"/api/reports/{r1['id']}/ai-analysis", headers=self.h_handler).status_code, 200)

        r2 = self.client.post("/api/reports", json={
            "reporter_type": "victim", "location": "Pune",
            "description": "Today my husband attacked me with a knife in Pune again. SECRET_NAME_B",
        }).json()

        captured_link_payloads = []

        def fake_post(state, questions, timeout=10):
            captured_link_payloads.append(state)
            return {"answers": {"same_perpetrator_likely": {"noul": 0.88, "confidence": 0.9}}}

        with patch("app.ai.case_linker.jev_credentials", return_value=("k", "https://example.test")), \
             patch("app.ai.case_linker._post_jev", side_effect=fake_post):
            a2 = self.client.post(f"/api/reports/{r2['id']}/ai-analysis", headers=self.h_handler)
        self.assertEqual(a2.status_code, 200)
        a2_body = a2.json()
        self.assertTrue(a2_body["input_sha256"])
        self.assertEqual(a2_body["rules_version"], "1.0.0")
        self.assertGreaterEqual(len(a2_body["trace"]), 5)
        self.assertNotIn("SECRET_NAME_B", json.dumps(a2_body["trace"]))

        # Verify Jev link call payload has ZERO narrative/secrets
        self.assertEqual(len(captured_link_payloads), 1)
        self.assertNotIn("SECRET_NAME_A", captured_link_payloads[0])
        self.assertNotIn("SECRET_NAME_B", captured_link_payloads[0])

        # RBAC on links
        self.assertEqual(self.client.get(f"/api/reports/{r2['id']}/links", headers=self.h_viewer).status_code, 403)
        self.assertEqual(self.client.get(f"/api/reports/{r2['id']}/links", headers=self.h_other).status_code, 403)

        links = self.client.get(f"/api/reports/{r2['id']}/links", headers=self.h_handler).json()
        self.assertGreaterEqual(len(links), 1)
        self.assertNotIn("description", json.dumps(links))
        lid = links[0]["id"]
        conf = self.client.patch(f"/api/reports/{r2['id']}/links/{lid}", json={"status": "confirmed"}, headers=self.h_handler)
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "confirmed")

    def test_05_support_card_and_leakage_sentinel(self):
        sub = self.client.post("/api/reports", json={"reporter_type": "victim", "description": "Support card test report."}).json()
        rid, cid, pp = sub["id"], sub["case_id"], sub["passphrase"]

        shared = self.client.post(f"/api/reports/{rid}/share-support-card", json={"pathway": "shelter"}, headers=self.h_handler)
        self.assertEqual(shared.status_code, 200)
        self.assertEqual(shared.json()["message_type"], "resource_card")

        msgs = self.client.get(f"/api/reports/by-case/{cid}/messages?passphrase={pp}").json()
        self.assertTrue(any(m["message_type"] == "resource_card" and "181" in m["body"] for m in msgs))

        db = SessionLocal()
        try:
            combined = " ".join(json.dumps(a.details or {}) for a in db.query(AuditLog).all()) + " " + \
                       " ".join(json.dumps(e.meta or {}) for e in db.query(CaseEvent).all())
            self.assertNotIn("SENTINEL_URGENT_MSG_9A", combined)
            self.assertNotIn("SECRET_NAME_A", combined)
            self.assertNotIn("SECRET_NAME_B", combined)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
