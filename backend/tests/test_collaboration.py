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
from app.models import AuditLog, CaseAssignment, CollaborationEntry, Report


class CollaborationTests(unittest.TestCase):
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
                case_id="SR-770001",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="",
                description="Synthetic narrative for collaboration tests.",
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
        finally:
            db.close()

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_case_access_required(self):
        r = self.client.get(
            f"/api/reports/{self.report_id}/collaboration",
            headers=self.headers(self.unassigned),
        )
        self.assertEqual(r.status_code, 403, r.text)

    def test_staff_can_add_task_and_viewer_cannot(self):
        payload = {"kind": "task", "body": "Call back at a safe time"}
        r = self.client.post(
            f"/api/reports/{self.report_id}/collaboration",
            json=payload,
            headers=self.headers(self.handler),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["kind"], "task")
        denied = self.client.post(
            f"/api/reports/{self.report_id}/collaboration",
            json=payload,
            headers=self.headers(self.viewer),
        )
        self.assertEqual(denied.status_code, 403, denied.text)

    def test_collaboration_audit_has_no_body(self):
        self.client.post(
            f"/api/reports/{self.report_id}/collaboration",
            json={"kind": "note", "body": "Synthetic coordination note"},
            headers=self.headers(self.handler),
        )
        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "collaboration_entry_added").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].details["case_id"], "SR-770001")
            self.assertNotIn("body", logs[0].details)
            self.assertNotIn("Synthetic coordination note", str(logs[0].details))
        finally:
            db.close()

    def test_websocket_requires_case_access(self):
        with self.client.websocket_connect(f"/ws/reports/{self.report_id}/collaboration") as ws:
            ws.send_json({"token": self.unassigned})
            with self.assertRaises(Exception):
                ws.receive_json()
