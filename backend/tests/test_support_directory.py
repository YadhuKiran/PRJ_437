import json
import os
import tempfile
import unittest

os.environ.setdefault("AI_PROVIDER", "mock")
if not os.environ.get("DATABASE_URL") or os.environ["DATABASE_URL"].startswith("sqlite:///./"):
    db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    db_file.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.name}"
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only")

from fastapi.testclient import TestClient

from app import config
from app.auth import create_token, create_user
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AuditLog, CaseAssignment, Report

ENTRIES = [
    {
        "id": "synthetic-housing",
        "name": "Synthetic Housing Support",
        "region": "north",
        "services": ["housing", "safety"],
        "summary": "Synthetic housing referral entry.",
        "contact_label": "Synthetic contact label",
        "contact_value": "synthetic-value-1",
        "availability": "Synthetic hours",
    },
    {
        "id": "synthetic-legal",
        "name": "Synthetic Legal Aid",
        "region": "south",
        "services": ["legal"],
        "summary": "Synthetic legal referral entry.",
        "contact_label": "Synthetic contact label",
        "contact_value": "synthetic-value-2",
        "availability": "Synthetic hours",
    },
]


class SupportDirectoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        self.original = config.SUPPORT_DIRECTORY_JSON
        config.SUPPORT_DIRECTORY_JSON = json.dumps(ENTRIES)
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            admin = create_user(db, "admin", "Admin123!", "admin")
            handler = create_user(db, "handler", "Handler123!", "case_handler")
            report = Report(
                case_id="SR-660001",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="",
                description="Synthetic narrative for support directory tests.",
            )
            db.add(report)
            db.commit()
            db.refresh(report)
            db.add(CaseAssignment(report_id=report.id, user_id=handler.id, assigned_by=admin.id))
            db.commit()
            self.report_id = report.id
            self.admin = create_token(admin)
            self.handler = create_token(handler)
            unassigned = create_user(db, "unassigned", "Unassigned123!", "case_handler")
            self.unassigned = create_token(unassigned)
        finally:
            db.close()

    def tearDown(self):
        config.SUPPORT_DIRECTORY_JSON = self.original

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_directory_requires_case_assignment(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/support-directory",
            headers=self.headers(self.unassigned),
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_directory_filters_and_never_logs_contact_values(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/support-directory?region=north&service=housing",
            headers=self.headers(self.handler),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["configured"])
        self.assertEqual(body["source"], "deployment-configured")
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["entries"][0]["id"], "synthetic-housing")
        self.assertIn("does not contact anyone", body["notice"])
        self.assertNotIn("Synthetic narrative", str(body))

        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "support_directory_viewed").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].details, {"case_id": "SR-660001", "count": 1})
            self.assertNotIn("synthetic-value-1", str(logs[0].details))
        finally:
            db.close()

    def test_invalid_configuration_fails_closed(self):
        config.SUPPORT_DIRECTORY_JSON = "{not-json"
        r = self.client.get(
            f"/api/reports/{self.report_id}/support-directory",
            headers=self.headers(self.admin),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["configured"])
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["entries"], [])


if __name__ == "__main__":
    unittest.main()
