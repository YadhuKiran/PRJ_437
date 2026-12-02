"""Phase 9B tests: PDF/XLSX/CSV exports, shareable consent gate, evaluation runner, calibration, audit metadata."""
import base64
import io
import json
import os
import re
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["AI_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-for-phase9b-only"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from app import config  # noqa: E402
config.AI_PROVIDER = "mock"

from app.auth import create_user  # noqa: E402
from app.database import Base, engine, SessionLocal  # noqa: E402
from app.models import AuditLog, User  # noqa: E402
import app.main as main_module  # noqa: E402


def _token(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decompress PDF ASCII85+FlateDecode streams + raw bytes to inspect rendered text."""
    parts = [pdf_bytes.decode("latin-1", errors="ignore")]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", pdf_bytes, re.S):
        raw_stream = m.group(1).strip()
        for candidate in (raw_stream, None):
            try:
                if candidate is None:
                    a85 = raw_stream if raw_stream.startswith(b"<~") else b"<~" + raw_stream
                    if not a85.endswith(b"~>"):
                        a85 += b"~>"
                    candidate = base64.a85decode(a85, adobe=True)
                parts.append(zlib.decompress(candidate).decode("latin-1", errors="ignore"))
                break
            except Exception:
                pass
    return "\n".join(parts)


class TestPhase9B(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.routers import reports as reports_router
        reports_router._RATE.clear()
        reports_router._MSG_RATE.clear()
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        for u, p, role in [
            ("admin9b", "Admin123!", "admin"),
            ("handler9b", "Handler123!", "case_handler"),
            ("viewer9b", "Viewer123!", "viewer"),
        ]:
            usr = db.query(User).filter_by(username=u).first()
            if not usr:
                usr = create_user(db, u, p, role)
        db.commit()
        db.close()
        cls.client = TestClient(main_module.app)
        cls.h_admin = {"Authorization": f"Bearer {_token(cls.client, 'admin9b', 'Admin123!')}"}
        cls.h_handler = {"Authorization": f"Bearer {_token(cls.client, 'handler9b', 'Handler123!')}"}
        cls.h_viewer = {"Authorization": f"Bearer {_token(cls.client, 'viewer9b', 'Viewer123!')}"}

        cls.sentinel_narrative = "SENTINEL_NARRATIVE_9B_SECRET"
        cls.sentinel_contact = "SENTINEL_CONTACT_9B@example.test"
        sub = cls.client.post("/api/reports", json={
            "reporter_type": "victim",
            "location": "Pune",
            "contact": cls.sentinel_contact,
            "description": f"{cls.sentinel_narrative} — he hit me with a knife yesterday.",
        }).json()
        cls.rid = sub["id"]
        cls.cid = sub["case_id"]
        cls.client.post(f"/api/reports/{cls.rid}/ai-analysis", headers=cls.h_handler)

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass

    def test_01_case_brief_pdf_internal_and_shareable_consent_gate(self):
        # Internal PDF valid
        r_int = self.client.get(f"/api/reports/{self.rid}/export/brief.pdf?mode=internal", headers=self.h_handler)
        self.assertEqual(r_int.status_code, 200)
        self.assertTrue(r_int.content.startswith(b"%PDF-1."))
        self.assertIn(self.sentinel_narrative, _extract_pdf_text(r_int.content))

        # Shareable without consent -> 409
        r_blk = self.client.get(f"/api/reports/{self.rid}/export/brief.pdf?mode=shareable&scope=shelter", headers=self.h_handler)
        self.assertEqual(r_blk.status_code, 409)

        # Admin imminent override -> 200 & audited
        r_ovr = self.client.get(
            f"/api/reports/{self.rid}/export/brief.pdf?mode=shareable&scope=shelter&imminent_danger_override=true&override_reason=Immediate+physical+danger+reported",
            headers=self.h_admin,
        )
        self.assertEqual(r_ovr.status_code, 200)
        self.assertTrue(r_ovr.content.startswith(b"%PDF-1."))

        # Grant consent -> handler shareable succeeds and excludes raw narrative & contact
        self.client.post(
            f"/api/reports/{self.rid}/consents",
            json={"scope": "shelter", "status": "granted", "note": "Reporter consented"},
            headers=self.h_handler,
        )
        r_sh = self.client.get(f"/api/reports/{self.rid}/export/brief.pdf?mode=shareable&scope=shelter", headers=self.h_handler)
        self.assertEqual(r_sh.status_code, 200)
        self.assertTrue(r_sh.content.startswith(b"%PDF-1."))
        sh_text = _extract_pdf_text(r_sh.content)
        self.assertNotIn(self.sentinel_narrative, sh_text)
        self.assertNotIn(self.sentinel_contact, sh_text)

    def test_02_caseload_export_rbac_and_no_free_text(self):
        self.assertEqual(self.client.get("/api/staff/me/caseload.csv", headers=self.h_viewer).status_code, 403)
        self.assertEqual(self.client.get("/api/staff/me/caseload.csv?user_id=999", headers=self.h_handler).status_code, 403)

        csv_res = self.client.get("/api/staff/me/caseload.csv", headers=self.h_handler)
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn(self.cid, csv_res.text)
        self.assertNotIn(self.sentinel_narrative, csv_res.text)
        self.assertNotIn(self.sentinel_contact, csv_res.text)

        xlsx_res = self.client.get("/api/staff/me/caseload.xlsx", headers=self.h_handler)
        self.assertEqual(xlsx_res.status_code, 200)
        wb = load_workbook(io.BytesIO(xlsx_res.content))
        self.assertIn("Caseload", wb.sheetnames)

    def test_03_admin_exports_rbac_and_workbook_sheets(self):
        for path in ("/api/admin/export/report.pdf", "/api/admin/export/workbook.xlsx", "/api/admin/export/audit.csv"):
            self.assertEqual(self.client.get(path, headers=self.h_handler).status_code, 403)
            self.assertEqual(self.client.get(path, headers=self.h_viewer).status_code, 403)

        pdf_res = self.client.get("/api/admin/export/report.pdf", headers=self.h_admin)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-1."))

        wb_res = self.client.get("/api/admin/export/workbook.xlsx", headers=self.h_admin)
        self.assertEqual(wb_res.status_code, 200)
        wb = load_workbook(io.BytesIO(wb_res.content))
        self.assertEqual(wb.sheetnames, ["Summary", "Workload", "Cases", "Decisions", "Audit"])
        wb_text = " ".join(str(cell.value or "") for ws in wb.worksheets for row in ws.iter_rows() for cell in row)
        self.assertNotIn(self.sentinel_narrative, wb_text)
        self.assertNotIn(self.sentinel_contact, wb_text)

        aud_res = self.client.get("/api/admin/export/audit.csv", headers=self.h_admin)
        self.assertEqual(aud_res.status_code, 200)
        self.assertIn("case_brief_exported", aud_res.text)

    def test_04_evaluation_run_fixture_missing_404_and_calibration(self):
        # Live without key -> 409
        with patch("app.routers.evaluation.jev_credentials", return_value=("", "")):
            self.assertEqual(self.client.post("/api/admin/evaluation/run?provider=live", headers=self.h_admin).status_code, 409)

        # Missing dataset -> 404
        with patch("app.routers.evaluation.EVAL_DATASET_PATH", Path("/nonexistent/eval.json")):
            self.assertEqual(self.client.post("/api/admin/evaluation/run?provider=offline", headers=self.h_admin).status_code, 404)

        # Small fixture run
        tmp_eval = tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w", encoding="utf-8")
        json.dump([
            {
                "id": "E1", "lang": "en", "category": "physical",
                "text": "He hit me yesterday and threatened to kill me with a knife.",
                "expected_level": "HIGH", "expected_score": 80,
                "expected_indicators": {"death_threat": True, "weapon": True, "immediate": True, "recurring": False, "stalking": False, "tech": False},
            }
        ], tmp_eval)
        tmp_eval.close()
        try:
            with patch("app.routers.evaluation.EVAL_DATASET_PATH", Path(tmp_eval.name)):
                run_res = self.client.post("/api/admin/evaluation/run?provider=offline", headers=self.h_admin)
                self.assertEqual(run_res.status_code, 200, run_res.text)
                self.assertEqual(run_res.json()["n"], 1)
                self.assertEqual(run_res.json()["metrics"]["level_accuracy"], 1.0)
        finally:
            os.unlink(tmp_eval.name)

        latest = self.client.get("/api/admin/evaluation/latest", headers=self.h_admin)
        self.assertEqual(latest.status_code, 200)
        self.assertIsNotNone(latest.json()["run"])

        # Calibration insufficient_data (<20 live)
        cal = self.client.get("/api/admin/calibration", headers=self.h_admin)
        self.assertEqual(cal.status_code, 200)
        self.assertTrue(cal.json()["insufficient_data"])

        # Export audit rows contain metadata only
        db = SessionLocal()
        try:
            audits = " ".join(json.dumps(a.details or {}) for a in db.query(AuditLog).all())
            self.assertNotIn(self.sentinel_narrative, audits)
            self.assertNotIn(self.sentinel_contact, audits)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
