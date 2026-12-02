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
from app.models import AuditLog, CaseAssignment, Report, RiskAssessment


class PatternAnalysisTests(unittest.TestCase):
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
            outsider = create_user(db, "outsider", "Outsider123!", "case_handler")
            visible = Report(
                case_id="SR-880001", reporter_type="victim", contact="",
                location="Demo", incident_date="", description="Synthetic narrative one.",
            )
            hidden = Report(
                case_id="SR-880002", reporter_type="victim", contact="",
                location="Elsewhere", incident_date="", description="Synthetic narrative two.",
            )
            db.add_all([visible, hidden])
            db.commit()
            db.refresh(visible)
            db.refresh(hidden)
            db.add(CaseAssignment(report_id=visible.id, user_id=handler.id, assigned_by=admin.id))
            db.add_all([
                RiskAssessment(
                    report_id=visible.id,
                    risk_score=85,
                    risk_level="HIGH",
                    abuse_types=["physical"],
                    threat_indicators={"weapon_mentioned": True, "threat_detected": True},
                    ai_summary="Synthetic summary one.",
                ),
                RiskAssessment(
                    report_id=hidden.id,
                    risk_score=70,
                    risk_level="HIGH",
                    abuse_types=["physical"],
                    threat_indicators={"weapon_mentioned": True},
                    ai_summary="Synthetic summary two.",
                ),
            ])
            db.commit()
            self.handler = create_token(handler)
            self.outsider = create_token(outsider)
        finally:
            db.close()

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_aggregate_is_scoped_and_explains_indicators(self):
        r = self.client.get("/api/pattern-analysis", headers=self.headers(self.handler))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["cases_analyzed"], 1)
        self.assertEqual(body["levels"]["HIGH"], 1)
        weapon = next(item for item in body["indicators"] if item["indicator"] == "Weapon mentioned")
        self.assertEqual(weapon["count"], 1)
        self.assertEqual(weapon["percent"], 100)
        self.assertTrue(body["explanations"])
        self.assertNotIn("SR-880001", str(body))
        self.assertNotIn("Synthetic narrative", str(body))
        self.assertNotIn("Synthetic summary", str(body))

    def test_unassigned_handler_sees_no_cases(self):
        r = self.client.get("/api/pattern-analysis", headers=self.headers(self.outsider))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["cases_analyzed"], 0)
        self.assertIn("No analyzed cases", " ".join(r.json()["explanations"]))

    def test_audit_has_no_case_identifiers(self):
        self.client.get("/api/pattern-analysis", headers=self.headers(self.handler))
        db = SessionLocal()
        try:
            logs = db.query(AuditLog).filter(AuditLog.action == "pattern_analysis_viewed").all()
            self.assertEqual(len(logs), 1)
            self.assertNotIn("SR-880001", str(logs[0].details))
        finally:
            db.close()
