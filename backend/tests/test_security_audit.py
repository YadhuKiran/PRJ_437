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

from app.auth import create_token, create_user
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AuditLog, Report, CollaborationEntry, CaseAssignment
from app import config


class SecurityAuditTests(unittest.TestCase):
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
            report = Report(
                case_id="SR-990001",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="",
                description="Synthetic narrative for security audit.",
            )
            db.add(report)
            db.commit()
            db.refresh(report)
            db.add(CaseAssignment(report_id=report.id, user_id=handler.id, assigned_by=admin.id))
            db.commit()
            self.report_id = report.id
            self.handler = create_token(handler)
        finally:
            db.close()

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_audit_no_body_in_details(self):
        """audit details must never contain the victim narrative or contact values."""
        self.client.post(
            f"/api/reports/{self.report_id}/collaboration",
            json={"kind": "note", "body": "Synthetic coordination note"},
            headers=self.headers(self.handler),
        )
        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "collaboration_entry_added").all()
            self.assertEqual(len(logs), 1)
            # body must not appear in details
            self.assertNotIn("body", logs[0].details)
            # no narrative string
            self.assertNotIn("Synthetic coordination note", str(logs[0].details))
        finally:
            db.close()

    def test_ngo_portal_no_narrative_in_response(self):
        """NGO portal response must not contain narrative or case ID."""
        config.NGO_PORTAL_JSON = json.dumps([
            {
                "id": "ngo-safe",
                "name": "Safe Referral",
                "region": "north",
                "services": ["housing"],
                "summary": "Synthetic ngo summary.",
                "contact_label": "Synthetic contact label",
                "contact_value": "synthetic-value",
                "availability": "Synthetic hours",
            }
        ])
        r = self.client.get(
            f"/api/reports/{self.report_id}/ ngo-portal",
            headers=self.headers(self.handler),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        # notice contains the safe notice, not narrative
        self.assertIn("does not contact anyone", body["notice"])
        # entries must not contain the synthetic narrative string
        for entry in body["entries"]:
            self.assertNotIn("Synthetic narrative", str(entry))
        # no case ID leakage in the JSON (the response JSON should not have case_id key)
        self.assertNotIn("case_id", json.dumps(body))

    def test_pattern_analysis_no_case_identifiers(self):
        """pattern analysis response must not contain case identifiers."""
        r = self.client.get("/api/pattern-analysis", headers=self.headers(self.handler))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        # no case IDs in explanations or indicators
        for expl in body.get("explanations", []):
            self.assertNotIn("SR-", expl)
        for ind in body.get("indicators", []):
            self.assertNotIn("SR-", ind.get("indicator", ""))
        # cases_analyzed is a number, not a string ID
        self.assertIsInstance(body["cases_analyzed"], int)
