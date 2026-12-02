"""Safety-plan tests (Module 3): generation, edit, ephemeral, RBAC."""
import os
import tempfile
import unittest

os.environ.setdefault("AI_PROVIDER", "mock")
if not os.environ.get("DATABASE_URL") or os.environ["DATABASE_URL"].startswith("sqlite:///./"):
    _db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    _db.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{_db.name}"
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_token, create_user  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import CaseAssignment, Report, User  # noqa: E402
from app.safety_plan import generate_plan  # noqa: E402


class SafetyPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            admin = create_user(db, "admin", "Admin123!", "admin")
            viewer = create_user(db, "viewer", "Viewer123!", "viewer")
            handler = create_user(db, "handler", "Handler123!", "case_handler")
            report = Report(
                case_id="SR-910001", reporter_type="victim", contact="", location="Demo",
                incident_date="today", description="Synthetic narrative for safety plan tests.",
            )
            db.add(report)
            db.commit()
            db.refresh(report)
            self.report_id = report.id
            self.admin = create_token(admin)
            self.viewer = create_token(viewer)
            self.handler = create_token(handler)
        finally:
            db.close()

    def _h(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_generate_saves_plan(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.admin),
            json={"answers": {"immediate_danger": True, "children": True,
                              "emergency_contact": "Sister", "documents": True}},
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertIsNotNone(body["id"])
        content = body["content"]
        self.assertTrue(content["sections"])
        self.assertIn("112", content["disclaimer"])
        titles = [s["title"] for s in content["sections"]]
        self.assertIn("If you are in immediate danger", titles)
        self.assertIn("Children", titles)

        got = self.client.get(
            f"/api/reports/{self.report_id}/safety-plan", headers=self._h(self.admin)
        )
        self.assertEqual(got.status_code, 200)
        self.assertEqual(len(got.json()["content"]["sections"]), len(content["sections"]))

    def test_ephemeral_plan_is_not_persisted(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.admin),
            json={"answers": {}, "save": False},
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["ephemeral"])
        self.assertIsNone(body["id"])
        got = self.client.get(
            f"/api/reports/{self.report_id}/safety-plan", headers=self._h(self.admin)
        )
        self.assertEqual(got.status_code, 404)

    def test_plan_is_editable(self):
        created = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.admin), json={"answers": {}},
        ).json()
        content = created["content"]
        content["notes"] = "Personal note added by the case handler."
        first = content["sections"][0]["items"][0]
        first["done"] = True
        first["text"] = "Edited step text"
        r = self.client.put(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.admin), json={"content": content},
        )
        self.assertEqual(r.status_code, 200, r.text)
        reloaded = r.json()["content"]
        self.assertEqual(reloaded["notes"], "Personal note added by the case handler.")
        self.assertTrue(reloaded["sections"][0]["items"][0]["done"])

    def test_viewer_is_forbidden(self):
        r = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.viewer), json={"answers": {}},
        )
        self.assertEqual(r.status_code, 403)

    def test_case_handler_requires_case_assignment(self):
        denied = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.handler), json={"answers": {}},
        )
        self.assertEqual(denied.status_code, 403)
        db = SessionLocal()
        try:
            handler_id = db.query(User).filter_by(username="handler").first().id
            db.add(CaseAssignment(report_id=self.report_id, user_id=handler_id))
            db.commit()
        finally:
            db.close()
        allowed = self.client.post(
            f"/api/reports/{self.report_id}/safety-plan",
            headers=self._h(self.handler), json={"answers": {}},
        )
        self.assertEqual(allowed.status_code, 200, allowed.text)

    def test_generator_never_pressures_leaving(self):
        content = generate_plan({"living_situation": "with_partner"})
        text = " ".join(
            item["text"] for s in content["sections"] for item in s["items"]
        ).lower()
        self.assertNotIn("you must leave", text)
        self.assertNotIn("you should leave", text)


if __name__ == "__main__":
    unittest.main()
