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
from app.models import AuditLog, CaseAssignment, Report, User


class LegalRightsTests(unittest.TestCase):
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
            report = Report(
                case_id="SR-770001",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="",
                description="Synthetic narrative for legal-rights tests.",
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
            unassigned = create_user(db, "unassigned", "Unassigned123!", "case_handler")
            self.unassigned = create_token(unassigned)
        finally:
            db.close()

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_topics_require_case_assignment(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/legal-rights/topics",
            headers=self.headers(self.unassigned),
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_topics_are_static_and_source_attributed(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/legal-rights/topics",
            headers=self.headers(self.viewer),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["retrieval_mode"], "static-local-only")
        self.assertFalse(body["production_ready"])
        self.assertIn("not legal advice", body["disclaimer"])
        self.assertTrue(body["items"])
        for item in body["items"]:
            self.assertTrue(item["source_label"])
            self.assertEqual(item["jurisdiction"], "generic")
            self.assertEqual(item["review_status"], "prototype-unreviewed")
            self.assertEqual(item["source_version"], "2026-12-02-prototype")
            self.assertNotIn("body", item)

    def test_retrieve_requires_confirmation(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/legal-rights/retrieve",
            headers=self.headers(self.admin),
            json={"query": "housing rights", "confirm_understood": False},
        )
        self.assertEqual(r.status_code, 400, r.text)

    def test_retrieve_returns_selected_static_content_without_query_persistence(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/legal-rights/retrieve",
            headers=self.headers(self.handler),
            json={"query": "housing tenancy rights", "confirm_understood": True},
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["confirmed"])
        self.assertFalse(body["production_ready"])
        self.assertTrue(body["count"])
        self.assertEqual(body["retrieval_mode"], "static-local-only")
        self.assertTrue(any(item["id"] == "housing-work" for item in body["items"]))
        self.assertNotIn("housing tenancy rights", str(body))
        for item in body["items"]:
            self.assertEqual(item["source_status"], "static-prototype-not-legal-advice")
            self.assertTrue(item["source_label"])

        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "legal_rights_retrieved").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].details, {"case_id": "SR-770001", "count": body["count"], "confirmed": True})
        finally:
            db.close()

    def test_retrieve_requires_case_assignment(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/legal-rights/retrieve",
            headers=self.headers(self.unassigned),
            json={"query": "documents", "confirm_understood": True},
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_governance_is_admin_only_and_marks_corpus_unreviewed(self):
        denied = self.client.get(
            "/api/legal-rights/governance",
            headers=self.headers(self.handler),
        )
        self.assertEqual(denied.status_code, 403, denied.text)

        r = self.client.get(
            "/api/legal-rights/governance",
            headers=self.headers(self.admin),
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["source_version"], "2026-12-02-prototype")
        self.assertEqual(body["default_jurisdiction"], "generic")
        self.assertFalse(body["production_ready"])
        self.assertTrue(body["review_required"])
        self.assertIn("jurisdiction", body["notice"])
        self.assertTrue(body["items"])
        for item in body["items"]:
            self.assertEqual(item["review_status"], "prototype-unreviewed")

        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "legal_rights_governance_viewed").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(
                logs[0].details,
                {"source_version": "2026-12-02-prototype", "count": len(body["items"])},
            )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
