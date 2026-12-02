import json
import os
import tempfile
import unittest

from app import config

os.environ.setdefault("AI_PROVIDER", "mock")
if not os.environ.get("DATABASE_URL") or os.environ["DATABASE_URL"].startswith("sqlite:///./"):
    db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    db_file.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.name}"
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only")

from fastapi.testclient import TestClient

from app.auth import create_token, create_user
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AuditLog, CaseAssignment, Report


class VettedReferralTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            admin = create_user(db, "admin", "Admin123!", "admin")
            handler = create_user(db, "handler", "Handler123!", "case_handler")
            viewer = create_user(db, "viewer", "Viewer123!", "viewer")
            unassigned = create_user(db, "unassigned", "Unassigned123!", "case_handler")
            report = Report(
                case_id="SR-880003",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="",
                description="Synthetic narrative for vetted referral tests.",
            )
            db.add(report)
            db.commit()
            db.refresh(report)
            db.add(CaseAssignment(report_id=report.id, user_id=handler.id, assigned_by=admin.id))
            db.add(CaseAssignment(report_id=report.id, user_id=viewer.id, assigned_by=admin.id))
            db.commit()
            self.report_id = report.id
            self.admin = create_token(admin)
            self.handler = create_token(handler)
            self.viewer = create_token(viewer)
            self.unassigned = create_token(unassigned)
            # seed ngo + legal-aid config
            config.NGO_PORTAL_JSON = json.dumps([
                {
                    "id": "ngo-housing",
                    "name": "Synthetic Housing Ngo",
                    "region": "north",
                    "services": ["housing", "safety"],
                    "summary": "Synthetic ngo summary.",
                    "contact_label": "Synthetic contact label",
                    "contact_value": "synthetic-ngo-value",
                    "availability": "Synthetic hours",
                }
            ])
            config.LEGAL_AID_APPOINTMENTS_JSON = json.dumps([
                {
                    "id": "legal-aid-1",
                    "name": "Synthetic Legal Aid",
                    "region": "south",
                    "service": "legal",
                    "summary": "Synthetic legal aid summary.",
                    "contact_label": "Synthetic contact label",
                    "contact_value": "synthetic-legal-value",
                    "availability": "Synthetic hours",
                    "appointment_label": "Book appointment",
                }
            ])
        finally:
            db.close()

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_ngo_portal_requires_case_assignment(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/ ngo-portal",
            headers=self.headers(self.unassigned),
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_legal_aid_appointments_requires_case_assignment(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/ legal-aid-appointments",
            headers=self.headers(self.unassigned),
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_ngo_portal_filters_and_no_body_in_audit(self):
        config.NGO_PORTAL_JSON = json.dumps([
            {
                "id": "ngo-housing",
                "name": "Synthetic Housing Ngo",
                "region": "north",
                "services": ["housing", "safety"],
                "summary": "Synthetic ngo summary.",
                "contact_label": "Synthetic contact label",
                "contact_value": "synthetic-ngo-value",
                "availability": "Synthetic hours",
            }
        ])
        r = self.client.get(
            f"/api/reports/{self.report_id}/ ngo-portal?region=north&service=housing",
            headers=self.headers(self.handler),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["configured"])
        self.assertEqual(body["source"], "deployment-configured")
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["entries"][0]["id"], "ngo-housing")
        self.assertIn("does not contact anyone", body["notice"])
        self.assertNotIn("Synthetic narrative", str(body))

        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == " ngo_portal_viewed").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].details["case_id"], "SR-880003")
            self.assertNotIn("synthetic-ngo-value", str(logs[0].details))
        finally:
            db.close()

    def test_legal_aid_appointments_filter_and_audit(self):
        config.LEGAL_AID_APPOINTMENTS_JSON = json.dumps([
            {
                "id": "legal-aid-1",
                "name": "Synthetic Legal Aid",
                "region": "south",
                "service": "legal",
                "summary": "Synthetic legal aid summary.",
                "contact_label": "Synthetic contact label",
                "contact_value": "synthetic-legal-value",
                "availability": "Synthetic hours",
                "appointment_label": "Book appointment",
            }
        ])
        r = self.client.get(
            f"/api/reports/{self.report_id}/ legal-aid-appointments?region=south&service=legal",
            headers=self.headers(self.handler),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["configured"])
        self.assertEqual(body["source"], "deployment-configured")
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["entries"][0]["id"], "legal-aid-1")
        self.assertIn("does not contact anyone", body["notice"])
        self.assertNotIn("Synthetic narrative", str(body))

        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "legal_aid_appointment_viewed").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].details["case_id"], "SR-880003")
            self.assertNotIn("synthetic-legal-value", str(logs[0].details))
        finally:
            db.close()

    def test_invalid_configuration_fails_closed(self):
        config.NGO_PORTAL_JSON = "{not-json"
        r = self.client.get(
            f"/api/reports/{self.report_id}/ ngo-portal",
            headers=self.headers(self.admin),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["configured"])
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["entries"], [])

    def test_legal_aid_invalid_configuration_fails_closed(self):
        config.LEGAL_AID_APPOINTMENTS_JSON = "{bad"
        r = self.client.get(
            f"/api/reports/{self.report_id}/ legal-aid-appointments",
            headers=self.headers(self.admin),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["configured"])
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["entries"], [])


if __name__ == "__main__":
    unittest.main()
