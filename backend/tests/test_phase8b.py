"""Phase 8B tests: local extractor, redaction-before-Jev ordering, fields RBAC, coarse/precise location & audit, health."""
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
os.environ["JWT_SECRET"] = "test-secret-for-phase8b-only"

from fastapi.testclient import TestClient  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.auth import create_user  # noqa: E402
from app.models import AuditLog, User  # noqa: E402
from app.ai.extractor import extract_fields  # noqa: E402
from app.ai.jev_provider import JevProvider  # noqa: E402
import app.main as main_module  # noqa: E402


def _token(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


class TestPhase8B(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [
            ("admin8b", "Admin123!", "admin"),
            ("handler8b", "Handler123!", "case_handler"),
            ("other8b", "Other123!", "case_handler"),
            ("viewer8b", "Viewer123!", "viewer"),
        ]:
            if not db.query(User).filter_by(username=u).first():
                create_user(db, u, p, role)
        db.close()
        cls.client = TestClient(main_module.app)
        cls.h_admin = {"Authorization": f"Bearer {_token(cls.client, 'admin8b', 'Admin123!')}"}
        cls.h_handler = {"Authorization": f"Bearer {_token(cls.client, 'handler8b', 'Handler123!')}"}
        cls.h_other = {"Authorization": f"Bearer {_token(cls.client, 'other8b', 'Other123!')}"}
        cls.h_viewer = {"Authorization": f"Bearer {_token(cls.client, 'viewer8b', 'Viewer123!')}"}

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def test_01_extractor_dates_hinglish_city_weapon_negation_relationship(self):
        ref = datetime.datetime(2026, 4, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)

        f1 = {f.field: f.value for f in extract_fields("Kal my husband hit me in Bandra with a chaku.", ref)}
        self.assertEqual(f1["incident_date"], "2026-04-09")
        self.assertEqual(f1["perpetrator_relationship"], "partner")
        self.assertEqual(f1["incident_locality"], "Bandra")
        self.assertEqual(f1["incident_city"], "Mumbai")
        self.assertEqual(f1["weapon_type"], "knife")

        f2 = {f.field: f.value for f in extract_fields("Parso my in-laws in Bengluru threatened me, no weapon was used.", ref)}
        self.assertEqual(f2["incident_date"], "2026-04-08")
        self.assertEqual(f2["perpetrator_relationship"], "in_laws")
        self.assertEqual(f2["incident_city"], "Bengaluru")
        self.assertNotIn("weapon_type", f2)

        f3 = {f.field: f.value for f in extract_fields("On 12 March my ex-husband attacked me with a bandook. Call 9876543210 or mail help8b@example.test.", ref)}
        self.assertEqual(f3["incident_date"], "2026-03-12")
        self.assertEqual(f3["perpetrator_relationship"], "ex_partner")
        self.assertEqual(f3["weapon_type"], "gun")
        self.assertEqual(f3["contact_phone"], "9876543210")
        self.assertEqual(f3["contact_email"], "help8b@example.test")

    def test_02_redaction_before_jev_ordering_and_new_choices(self):
        captured_states: list[str] = []

        def fake_post(state: str, questions: dict, timeout: int = 15) -> dict:
            captured_states.append(state)
            return {
                "model": "jev-test",
                "answers": {
                    qid: ({"noul": 0.7, "confidence": 0.85} if q["type"] == "noul" else {"choice": "today", "confidence": 0.8})
                    for qid, q in questions.items()
                },
            }

        raw = "Today my husband threatened me in Pune. Reach me at 9876543210 or victim8b@example.test."
        with patch("app.ai.jev_provider.jev_credentials", return_value=("fake-key", "https://example.test/v1/systemone")), \
             patch("app.ai.jev_provider._post_jev", side_effect=fake_post):
            prov = JevProvider()
            prov.analyze(raw, reporter_type="victim")

        self.assertEqual(len(captured_states), 2)
        for st in captured_states:
            self.assertNotIn("9876543210", st)
            self.assertNotIn("victim8b@example.test", st)
            self.assertIn("[PHONE]", st)
            self.assertIn("[EMAIL]", st)
        self.assertIn("incident_recency", prov.last_meta["jev_answers"])
        self.assertIn("perpetrator_relationship", prov.last_meta["jev_answers"])

    def test_03_fields_rbac_and_confirm_edit_reject(self):
        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "location": "",
            "incident_date": "",
            "description": "Yesterday my husband threatened me with a knife in Pune.",
        })
        self.assertEqual(sub.status_code, 200, sub.text)
        rid = sub.json()["id"]
        claim = self.client.post(f"/api/reports/{rid}/claim", headers=self.h_handler)
        if claim.status_code == 409:
            staff = self.client.get("/api/staff", headers=self.h_admin).json()
            hid = next(u["id"] for u in staff if u["username"] == "handler8b")
            self.client.post(f"/api/reports/{rid}/assign", headers=self.h_admin, json={"user_id": hid, "reason": "Test setup"})
        else:
            self.assertEqual(claim.status_code, 200)

        # RBAC: viewer & non-owner blocked
        self.assertEqual(self.client.get(f"/api/reports/{rid}/fields", headers=self.h_viewer).status_code, 403)
        self.assertEqual(self.client.get(f"/api/reports/{rid}/fields", headers=self.h_other).status_code, 403)

        fields = self.client.get(f"/api/reports/{rid}/fields", headers=self.h_handler).json()
        self.assertTrue(any(f["field"] == "weapon_type" and f["value"] == "knife" for f in fields))
        self.assertTrue(any(f["field"] == "incident_city" and f["value"] == "Pune" for f in fields))

        weapon_row = next(f for f in fields if f["field"] == "weapon_type")
        conf = self.client.patch(
            f"/api/reports/{rid}/fields/{weapon_row['id']}",
            json={"status": "confirmed"},
            headers=self.h_handler,
        )
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "confirmed")

        city_row = next(f for f in fields if f["field"] == "incident_city")
        ed = self.client.patch(
            f"/api/reports/{rid}/fields/{city_row['id']}",
            json={"status": "edited", "value": "Mumbai"},
            headers=self.h_handler,
        )
        self.assertEqual(ed.status_code, 200)
        self.assertEqual(ed.json()["value"], "Mumbai")
        self.assertEqual(ed.json()["source"], "staff")

        # Re-extract must not overwrite confirmed/edited rows
        re_ex = self.client.post(f"/api/reports/{rid}/re-extract", headers=self.h_handler)
        self.assertEqual(re_ex.status_code, 200)
        after = re_ex.json()
        self.assertEqual(next(f for f in after if f["field"] == "incident_city")["value"], "Mumbai")

    def test_04_location_coarse_precise_and_audit(self):
        sub = self.client.post("/api/reports", json={
            "reporter_type": "anonymous",
            "loc_lat_coarse": 18.524,
            "loc_lon_coarse": 73.859,
            "loc_kind": "reporter_current",
            "loc_precise": "18.520430, 73.856744",
            "description": "Anonymous report with consented location and no contact.",
        })
        self.assertEqual(sub.status_code, 200, sub.text)
        rid = sub.json()["id"]
        claim = self.client.post(f"/api/reports/{rid}/claim", headers=self.h_handler)
        if claim.status_code == 409:
            staff = self.client.get("/api/staff", headers=self.h_admin).json()
            hid = next(u["id"] for u in staff if u["username"] == "handler8b")
            self.client.post(f"/api/reports/{rid}/assign", headers=self.h_admin, json={"user_id": hid, "reason": "Test setup"})
        else:
            self.assertEqual(claim.status_code, 200)

        # Viewer never sees location metadata or precise coordinates
        v_det = self.client.get(f"/api/reports/{rid}", headers=self.h_viewer).json()
        self.assertNotIn("loc_city", v_det)
        self.assertNotIn("loc_precise", v_det)
        self.assertNotIn("has_precise_location", v_det)

        # Handler sees rounded coarse coords + nearest city (Pune), not raw precise coords
        h_det = self.client.get(f"/api/reports/{rid}", headers=self.h_handler).json()
        self.assertEqual(h_det["loc_city"], "Pune")
        self.assertEqual(h_det["loc_lat_coarse"], 18.52)
        self.assertEqual(h_det["loc_lon_coarse"], 73.86)
        self.assertTrue(h_det["has_precise_location"])
        self.assertNotIn("loc_precise", h_det)

        # Reveal exact location writes audit event precise_location_viewed without coordinates
        rev = self.client.post(f"/api/reports/{rid}/reveal-precise-location", headers=self.h_handler)
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json()["loc_precise"], "18.520430, 73.856744")

        db = SessionLocal()
        try:
            audits = db.query(AuditLog).filter(AuditLog.action == "precise_location_viewed", AuditLog.report_id == rid).all()
            self.assertEqual(len(audits), 1)
            details_str = json.dumps(audits[0].details or {})
            self.assertNotIn("18.520430", details_str)
            self.assertNotIn("73.856744", details_str)
        finally:
            db.close()

    def test_05_health_reports_db_backend_and_encryption_enabled(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn(body["db_backend"], ("sqlite", "postgres"))
        self.assertIsInstance(body["encryption_enabled"], bool)
        self.assertNotIn("sqlite:///", json.dumps(body))


if __name__ == "__main__":
    unittest.main()
