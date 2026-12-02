"""Evidence vault tests: encryption round-trip, RBAC, integrity tampering and
irreversible redaction. Uses a disposable DB and evidence directory."""
import hashlib
import io
import os
import tempfile
import unittest

# Configure a disposable environment BEFORE the first app import.
os.environ.setdefault("AI_PROVIDER", "mock")
if not os.environ.get("DATABASE_URL") or os.environ["DATABASE_URL"].startswith("sqlite:///./"):
    _db_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    _db_tmp.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{_db_tmp.name}"
_ev_dir = tempfile.mkdtemp(prefix="safereport-evidence-")
_kek_hex = "11" * 32
os.environ["EVIDENCE_DIR"] = _ev_dir
os.environ["EVIDENCE_KEK"] = _kek_hex
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import config  # noqa: E402

# Make these effective even if config was imported by an earlier test module.
config.EVIDENCE_DIR = _ev_dir
config.EVIDENCE_KEK = _kek_hex
config.RATE_LIMIT_EVIDENCE = 10_000

from app.auth import create_token, create_user  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import CaseAssignment, Evidence, Report, User  # noqa: E402


def _png(color=(255, 255, 255), size=(10, 10)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class EvidenceVaultTests(unittest.TestCase):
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
                case_id="SR-900001",
                reporter_type="victim",
                contact="",
                location="Demo",
                incident_date="today",
                description="Synthetic test narrative for evidence tests.",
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

    def _upload(self, data: bytes, name="proof.png", mime="image/png", token=None):
        return self.client.post(
            f"/api/reports/{self.report_id}/evidence",
            headers=self._h(token or self.admin),
            files={"file": (name, data, mime)},
            data={"category": "image", "description": "test"},
        )

    def test_upload_download_roundtrip_and_hash(self):
        data = _png()
        r = self._upload(data)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["sha256"], hashlib.sha256(data).hexdigest())
        self.assertTrue(body["integrity_ok"])
        self.assertEqual(body["size_bytes"], len(data))

        listing = self.client.get(
            f"/api/reports/{self.report_id}/evidence", headers=self._h(self.admin)
        )
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()["items"]), 1)

        dl = self.client.get(f"/api/evidence/{body['id']}/download", headers=self._h(self.admin))
        self.assertEqual(dl.status_code, 200, dl.text)
        self.assertEqual(dl.content, data)
        self.assertEqual(dl.headers["content-type"], "image/png")
        self.assertIn("attachment", dl.headers.get("content-disposition", ""))

    def test_viewer_cannot_touch_evidence(self):
        data = _png()
        up = self._upload(data, token=self.viewer)
        self.assertEqual(up.status_code, 403)
        listing = self.client.get(
            f"/api/reports/{self.report_id}/evidence", headers=self._h(self.viewer)
        )
        self.assertEqual(listing.status_code, 403)

    def test_case_handler_requires_case_assignment(self):
        data = _png()
        denied = self._upload(data, token=self.handler)
        self.assertEqual(denied.status_code, 403)
        db = SessionLocal()
        try:
            handler_id = db.query(User).filter_by(username="handler").first().id
            db.add(CaseAssignment(report_id=self.report_id, user_id=handler_id))
            db.commit()
        finally:
            db.close()
        allowed = self._upload(data, token=self.handler)
        self.assertEqual(allowed.status_code, 200, allowed.text)

    def test_integrity_tamper_is_detected(self):
        data = _png()
        body = self._upload(data).json()
        blob_path = os.path.join(_ev_dir, f"{body['id']}.bin")
        with open(blob_path, "r+b") as fh:
            fh.seek(-1, os.SEEK_END)
            last = fh.read(1)
            fh.seek(-1, os.SEEK_END)
            fh.write(bytes([last[0] ^ 0xFF]))
        verify = self.client.post(
            f"/api/evidence/{body['id']}/verify", headers=self._h(self.admin)
        )
        self.assertEqual(verify.status_code, 200, verify.text)
        self.assertFalse(verify.json()["ok"])
        dl = self.client.get(f"/api/evidence/{body['id']}/download", headers=self._h(self.admin))
        self.assertEqual(dl.status_code, 409)

    def test_redaction_creates_copy_and_preserves_original(self):
        data = _png(color=(255, 255, 255))
        body = self._upload(data).json()
        r = self.client.post(
            f"/api/evidence/{body['id']}/redact",
            headers=self._h(self.admin),
            json={"regions": [{"x": 0, "y": 0, "w": 5, "h": 5}]},
        )
        self.assertEqual(r.status_code, 200, r.text)
        copy = r.json()
        self.assertTrue(copy["is_redacted"])
        self.assertEqual(copy["parent_evidence_id"], body["id"])

        # Original bytes are untouched.
        orig = self.client.get(
            f"/api/evidence/{body['id']}/download", headers=self._h(self.admin)
        )
        self.assertEqual(orig.content, data)

        # Redacted output is a PNG with a black region burned in.
        red = self.client.get(
            f"/api/evidence/{copy['id']}/download", headers=self._h(self.admin)
        )
        self.assertEqual(red.status_code, 200, red.text)
        img = Image.open(io.BytesIO(red.content)).convert("RGB")
        self.assertEqual(img.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(img.getpixel((9, 9)), (255, 255, 255))

    def test_unsupported_or_mismatched_type_rejected(self):
        bad = self._upload(b"MZ\x90\x00 not really", name="payload.exe", mime="application/octet-stream")
        self.assertEqual(bad.status_code, 415)
        mismatch = self._upload(_png(), name="photo.png", mime="application/pdf")
        self.assertEqual(mismatch.status_code, 415)

    def test_malware_signature_rejected(self):
        from app.evidence_store import _EICAR
        r = self._upload(_EICAR, name="note.txt", mime="text/plain")
        self.assertEqual(r.status_code, 415)
        self.assertIn("malware", r.text.lower())

    def test_eicar_rejected_even_when_external_scan_disabled(self):
        from app.evidence_store import _EICAR
        original = config.MALWARE_SCAN_ENABLED
        config.MALWARE_SCAN_ENABLED = False
        try:
            r = self._upload(_EICAR, name="note.txt", mime="text/plain")
        finally:
            config.MALWARE_SCAN_ENABLED = original
        self.assertEqual(r.status_code, 415)
        self.assertIn("malware", r.text.lower())

    def test_pdf_pii_redaction_removes_matches(self):
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Email alice@example.com phone 9876543210")
        page.insert_text((72, 100), "SAFE TEXT REMAINS")
        pdf = doc.tobytes()
        doc.close()

        up = self._upload(pdf, name="report.pdf", mime="application/pdf")
        self.assertEqual(up.status_code, 200, up.text)
        body = up.json()

        r = self.client.post(
            f"/api/evidence/{body['id']}/redact",
            headers=self._h(self.admin),
            json={"regions": [], "redact_pii": True},
        )
        self.assertEqual(r.status_code, 200, r.text)
        copy = r.json()
        self.assertTrue(copy["is_redacted"])
        self.assertEqual(copy["mime_type"], "application/pdf")

        red = self.client.get(
            f"/api/evidence/{copy['id']}/download", headers=self._h(self.admin)
        )
        self.assertEqual(red.status_code, 200, red.text)
        out = fitz.open(stream=red.content, filetype="pdf")
        text = "".join(p.get_text() for p in out)
        out.close()
        self.assertNotIn("alice@example.com", text)
        self.assertNotIn("9876543210", text)
        self.assertIn("SAFE TEXT REMAINS", text)


if __name__ == "__main__":
    unittest.main()
