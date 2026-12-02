"""Phase 2 tests: ownership, claim/assign, SLA, overdue, notes/referrals/messages, timeline, filters."""
import datetime
import json
import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from sqlalchemy import text

from app.auth import create_user
from app.database import SessionLocal
from app.models import Report, User
import test_api


class TestPhase2Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse test_api's initialized DB & client, and add a second handler.
        test_api.TestAPI.setUpClass()
        cls.client = test_api.TestAPI.client
        db = SessionLocal()
        try:
            u2 = db.query(User).filter_by(username="handler2").first()
            if not u2:
                u2 = create_user(db, "handler2", "Handler2Pass!", "case_handler")
            u2.is_available = False
            db.commit()
        finally:
            db.close()

    def _h(self, username, password):
        r = self.client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def _admin(self):
        return self._h("admin", "Admin123!")

    def _handler(self):
        return self._h("handler", "Handler123!")

    def _handler2(self):
        return self._h("handler2", "Handler2Pass!")

    def _viewer(self):
        return self._h("viewer", "Viewer123!")

    def _new_report(self, desc="He hit me yesterday and threatened to kill me. He keeps checking my phone and follows me."):
        from app.routers import reports as reports_router

        reports_router._RATE.clear()
        r = self.client.post("/api/reports", json={"reporter_type": "victim", "description": desc})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"], r.json()["case_id"]

    def test_01_claim_race_409_and_assign_rbac(self):
        # Temporarily mark handlers off-duty so report starts unassigned for manual claim race test
        db = SessionLocal()
        try:
            for u in db.query(User).filter(User.role == "case_handler").all():
                u.is_available = False
            db.commit()
        finally:
            db.close()
        try:
            rid, _ = self._new_report()
        finally:
            pass
        # Viewer cannot claim
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._viewer()).status_code, 403)
        # Handler claims unassigned case
        c1 = self.client.post(f"/api/reports/{rid}/claim", headers=self._handler())
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1.json()["assigned_to"], "handler")
        # Second claim -> 409 Conflict
        c2 = self.client.post(f"/api/reports/{rid}/claim", headers=self._handler2())
        self.assertEqual(c2.status_code, 409)

        # Handler cannot assign/reassign
        staff = self.client.get("/api/staff", headers=self._handler()).json()
        h2_id = next(u["id"] for u in staff if u["username"] == "handler2")
        self.assertEqual(
            self.client.post(f"/api/reports/{rid}/assign", headers=self._handler(),
                             json={"user_id": h2_id, "reason": "Transferring case"}).status_code,
            403,
        )
        # Admin reassigns to handler2
        a = self.client.post(f"/api/reports/{rid}/assign", headers=self._admin(),
                             json={"user_id": h2_id, "reason": "Workload balancing across handlers"})
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json()["assigned_to"], "handler2")

    def test_02_handler_blocked_on_other_case_and_viewer_blocked(self):
        rid, _ = self._new_report()
        claim = self.client.post(f"/api/reports/{rid}/claim", headers=self._handler())
        if claim.status_code == 409:
            staff = self.client.get("/api/staff", headers=self._admin()).json()
            hid = next(u["id"] for u in staff if u["username"] == "handler")
            self.client.post(f"/api/reports/{rid}/assign", headers=self._admin(), json={"user_id": hid, "reason": "Test setup"})
        else:
            self.assertEqual(claim.status_code, 200)

        # handler2 is blocked from detail, notes, referrals, messages, timeline, status, ai-analysis
        for method, path, payload in [
            ("GET", f"/api/reports/{rid}", None),
            ("GET", f"/api/reports/{rid}/notes", None),
            ("POST", f"/api/reports/{rid}/notes", {"body": "Attempted note"}),
            ("GET", f"/api/reports/{rid}/referrals", None),
            ("POST", f"/api/reports/{rid}/referrals", {"type": "shelter", "organization": "Safe Home"}),
            ("GET", f"/api/reports/{rid}/messages", None),
            ("POST", f"/api/reports/{rid}/messages", {"body": "Attempted msg"}),
            ("GET", f"/api/reports/{rid}/timeline", None),
            ("PATCH", f"/api/reports/{rid}/status", {"status": "under_review"}),
            ("POST", f"/api/reports/{rid}/ai-analysis", None),
        ]:
            res = self.client.request(method, path, headers=self._handler2(), json=payload)
            self.assertEqual(res.status_code, 403, f"{method} {path} expected 403, got {res.status_code}")

        # Viewer is blocked from notes, referrals, messages, timeline
        for path in [
            f"/api/reports/{rid}/notes",
            f"/api/reports/{rid}/referrals",
            f"/api/reports/{rid}/messages",
            f"/api/reports/{rid}/timeline",
        ]:
            self.assertEqual(self.client.get(path, headers=self._viewer()).status_code, 403)

    def test_03_sla_calc_override_first_response_and_overdue_single_event(self):
        rid, _ = self._new_report()
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._handler()).status_code, 200)

        # Unanalyzed case defaults to MEDIUM (24h from created_at)
        d0 = self.client.get(f"/api/reports/{rid}", headers=self._handler()).json()
        created = datetime.datetime.fromisoformat(d0["created_at"])
        due0 = datetime.datetime.fromisoformat(d0["sla_due_at"])
        self.assertAlmostEqual((due0 - created).total_seconds(), 24 * 3600, delta=5)

        # AI analysis -> HIGH (2h)
        ai = self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self._handler())
        self.assertEqual(ai.status_code, 200)
        d1 = self.client.get(f"/api/reports/{rid}", headers=self._handler()).json()
        due1 = datetime.datetime.fromisoformat(d1["sla_due_at"])
        self.assertAlmostEqual((due1 - created).total_seconds(), 2 * 3600, delta=5)

        # Override to LOW -> 72h
        ovr = self.client.post(f"/api/reports/{rid}/override-risk", headers=self._handler(),
                               json={"human_override": "LOW", "reason": "Verified low urgency context"})
        self.assertEqual(ovr.status_code, 200)
        d2 = self.client.get(f"/api/reports/{rid}", headers=self._handler()).json()
        due2 = datetime.datetime.fromisoformat(d2["sla_due_at"])
        self.assertAlmostEqual((due2 - created).total_seconds(), 72 * 3600, delta=5)

        # Force sla_due_at into the past -> overdue=True and single sla_breached event
        db = SessionLocal()
        try:
            rep = db.query(Report).filter(Report.id == rid).first()
            rep.sla_due_at = datetime.datetime.utcnow() - datetime.timedelta(hours=1)
            db.commit()
        finally:
            db.close()

        t1 = self.client.get(f"/api/reports/{rid}/timeline", headers=self._handler()).json()
        t2 = self.client.get(f"/api/reports/{rid}/timeline", headers=self._handler()).json()
        breaches = [e for e in t2 if e["event_type"] == "sla_breached"]
        self.assertEqual(len(breaches), 1)
        self.assertEqual(len(t1), len(t2))

        # First note by owner sets first_response_at and clears is_overdue
        n = self.client.post(f"/api/reports/{rid}/notes", headers=self._handler(), json={"body": "Called safely."})
        self.assertEqual(n.status_code, 200)
        d3 = self.client.get(f"/api/reports/{rid}", headers=self._handler()).json()
        self.assertIsNotNone(d3["first_response_at"])
        self.assertFalse(d3["is_overdue"])

    def test_04_close_reason_and_admin_reopen(self):
        rid, _ = self._new_report()
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._handler()).status_code, 200)

        # Closing without closed_reason -> 400
        bad = self.client.patch(f"/api/reports/{rid}/status", headers=self._handler(), json={"status": "closed"})
        self.assertEqual(bad.status_code, 400)

        # Closing with valid closed_reason -> 200
        ok = self.client.patch(
            f"/api/reports/{rid}/status",
            headers=self._handler(),
            json={"status": "closed", "closed_reason": "referred_out"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["closed_reason"], "referred_out")
        self.assertIsNotNone(ok.json()["closed_at"])

        # Handler cannot reopen -> 403; admin reopens and clears closed_reason/closed_at
        self.assertEqual(
            self.client.patch(f"/api/reports/{rid}/status", headers=self._handler(),
                              json={"status": "under_review"}).status_code,
            403,
        )
        reopen = self.client.patch(f"/api/reports/{rid}/status", headers=self._admin(),
                                   json={"status": "under_review"})
        self.assertEqual(reopen.status_code, 200)
        self.assertIsNone(reopen.json()["closed_reason"])
        self.assertIsNone(reopen.json()["closed_at"])

    def test_05_notes_referrals_messages_encryption_timeline_and_no_audit_leak(self):
        fkey = Fernet.generate_key().decode("ascii")
        note_sentinel = "SECRET_NOTE_SENTINEL_7722"
        msg_sentinel = "SECRET_MSG_SENTINEL_7722"
        ref_sentinel = "SECRET_REF_SENTINEL_7722"

        with patch.dict(os.environ, {"FIELD_ENCRYPTION_KEY": fkey}):
            rid, _ = self._new_report("He threatened me yesterday and keeps stalking me.")
            self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._handler()).status_code, 200)

            n = self.client.post(f"/api/reports/{rid}/notes", headers=self._handler(), json={"body": note_sentinel})
            self.assertEqual(n.status_code, 200)
            m = self.client.post(f"/api/reports/{rid}/messages", headers=self._handler(), json={"body": msg_sentinel})
            self.assertEqual(m.status_code, 200)
            ref = self.client.post(
                f"/api/reports/{rid}/referrals",
                headers=self._handler(),
                json={"type": "shelter", "organization": "Asha Shelter", "notes": ref_sentinel},
            )
            self.assertEqual(ref.status_code, 200)
            ref_id = ref.json()["id"]
            ref_patch = self.client.patch(
                f"/api/reports/{rid}/referrals/{ref_id}",
                headers=self._handler(),
                json={"status": "contacted"},
            )
            self.assertEqual(ref_patch.status_code, 200)
            self.assertEqual(ref_patch.json()["status"], "contacted")

            # Raw DB rows must be Fernet-encrypted
            db = SessionLocal()
            try:
                raw_n = db.execute(text("SELECT body FROM case_notes WHERE report_id = :r"), {"r": rid}).scalar()
                raw_m = db.execute(text("SELECT body FROM case_messages WHERE report_id = :r"), {"r": rid}).scalar()
                raw_ref = db.execute(text("SELECT notes FROM referrals WHERE id = :id"), {"id": ref_id}).scalar()
                self.assertTrue(raw_n.startswith("fernet:"))
                self.assertTrue(raw_m.startswith("fernet:"))
                self.assertTrue(raw_ref.startswith("fernet:"))
                self.assertNotIn(note_sentinel, raw_n)
                self.assertNotIn(msg_sentinel, raw_m)
                self.assertNotIn(ref_sentinel, raw_ref)
            finally:
                db.close()

            # Timeline order + audit leakage check
            tl = self.client.get(f"/api/reports/{rid}/timeline", headers=self._handler()).json()
            ev_types = [e["event_type"] for e in tl]
            self.assertEqual(
                ev_types,
                ["created", "claimed", "note_added", "message_sent", "referral_added", "referral_updated"],
            )
            audit_blob = json.dumps(self.client.get("/api/audit", headers=self._admin()).json())
            self.assertNotIn(note_sentinel, audit_blob)
            self.assertNotIn(msg_sentinel, audit_blob)
            self.assertNotIn(ref_sentinel, audit_blob)

            # Clean up encrypted rows before exiting FIELD_ENCRYPTION_KEY context
            db = SessionLocal()
            try:
                db.execute(text("DELETE FROM reports WHERE id = :r"), {"r": rid})
                db.commit()
            finally:
                db.close()

    def test_06_list_filters_and_staff_roster(self):
        rid_unassigned, cid_unassigned = self._new_report()
        rid_mine, cid_mine = self._new_report()
        self.assertEqual(self.client.post(f"/api/reports/{rid_mine}/claim", headers=self._handler()).status_code, 200)
        self.assertEqual(self.client.post(f"/api/reports/{rid_mine}/ai-analysis", headers=self._handler()).status_code, 200)

        unassigned_items = self.client.get("/api/reports?assigned=unassigned", headers=self._handler()).json()["items"]
        self.assertTrue(any(x["case_id"] == cid_unassigned for x in unassigned_items))
        self.assertFalse(any(x["case_id"] == cid_mine for x in unassigned_items))

        mine_items = self.client.get("/api/reports?assigned=me&level=HIGH", headers=self._handler()).json()["items"]
        mine_row = next(x for x in mine_items if x["case_id"] == cid_mine)
        self.assertEqual(mine_row["assigned_to"], "handler")
        self.assertEqual(mine_row["final_level"], "HIGH")
        self.assertIsNotNone(mine_row["sla_due_at"])
        self.assertIn("jev_urgency", mine_row)
        self.assertIn("jev_pathway", mine_row)

        staff = self.client.get("/api/staff", headers=self._handler()).json()
        roles = {u["role"] for u in staff}
        self.assertTrue(roles.issubset({"admin", "case_handler"}))
        self.assertTrue(any(u["username"] == "handler" and u["open_case_count"] >= 1 for u in staff))

    def test_07_reporter_messages_and_generic_assignment(self):
        from app.routers import reports as reports_router

        reports_router._RATE.clear()
        reports_router._MSG_RATE.clear()
        sub = self.client.post("/api/reports", json={
            "reporter_type": "victim",
            "description": "He threatened me yesterday and keeps following me.",
        })
        self.assertEqual(sub.status_code, 200)
        rid = sub.json()["id"]
        cid = sub.json()["case_id"]
        pp = sub.json()["passphrase"]

        # Unassigned -> assigned=False, no username
        st0 = self.client.get(f"/api/reports/by-case/{cid}?passphrase={pp}")
        self.assertEqual(st0.status_code, 200)
        self.assertFalse(st0.json()["assigned"])
        self.assertNotIn("assigned_to", st0.json())

        # Claim -> assigned=True (still no staff username leaked)
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._handler()).status_code, 200)
        st1 = self.client.get(f"/api/reports/by-case/{cid}?passphrase={pp}")
        self.assertTrue(st1.json()["assigned"])

        # Wrong passphrase -> neutral 404 on messages
        self.assertEqual(self.client.get(f"/api/reports/by-case/{cid}/messages?passphrase=bad-pass").status_code, 404)
        self.assertEqual(
            self.client.post(f"/api/reports/by-case/{cid}/messages?passphrase=bad-pass", json={"body": "hi"}).status_code,
            404,
        )

        # Reporter sends message + staff replies; no body leaked in audit_logs
        reporter_secret = "REPORTER_MSG_SENTINEL_8844"
        r_post = self.client.post(
            f"/api/reports/by-case/{cid}/messages?passphrase={pp}",
            json={"body": reporter_secret},
        )
        self.assertEqual(r_post.status_code, 200)
        self.assertEqual(r_post.json()["sender"], "reporter")

        s_post = self.client.post(
            f"/api/reports/{rid}/messages",
            headers=self._handler(),
            json={"body": "We received your update. Stay safe."},
        )
        self.assertEqual(s_post.status_code, 200)

        thread = self.client.get(f"/api/reports/by-case/{cid}/messages?passphrase={pp}").json()
        self.assertEqual([m["sender"] for m in thread], ["reporter", "staff"])

        tl = self.client.get(f"/api/reports/{rid}/timeline", headers=self._handler()).json()
        self.assertIn("message_received", [e["event_type"] for e in tl])

        audit_blob = json.dumps(self.client.get("/api/audit", headers=self._admin()).json())
        self.assertNotIn(reporter_secret, audit_blob)

    def test_08_admin_workload_insights_csv_and_privacy_mode(self):
        # Handler and viewer blocked from all /api/admin/* endpoints
        for path in ("/api/admin/workload", "/api/admin/insights", "/api/admin/export.csv"):
            self.assertEqual(self.client.get(path, headers=self._handler()).status_code, 403)
            self.assertEqual(self.client.get(path, headers=self._viewer()).status_code, 403)

        # Create a known report with sentinel narrative/contact to test CSV leakage
        secret_desc = "CSV_LEAK_SENTINEL_NARRATIVE_5511"
        secret_contact = "csv-leak-5511@example.test"
        rid, _ = self._new_report(secret_desc + " He threatened to kill me.")
        self.assertEqual(self.client.post(f"/api/reports/{rid}/claim", headers=self._handler()).status_code, 200)
        self.assertEqual(self.client.post(f"/api/reports/{rid}/ai-analysis", headers=self._handler()).status_code, 200)
        self.assertEqual(
            self.client.post(
                f"/api/reports/{rid}/override-risk",
                headers=self._handler(),
                json={"human_override": "HIGH", "reason": "Confirmed high risk"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/reports/{rid}/notes", headers=self._handler(), json={"body": secret_contact}).status_code,
            200,
        )

        wl = self.client.get("/api/admin/workload", headers=self._admin())
        self.assertEqual(wl.status_code, 200)
        h_row = next(h for h in wl.json()["handlers"] if h["username"] == "handler")
        for key in (
            "open_cases", "overdue_count", "needs_review_count",
            "avg_first_response_minutes", "median_first_response_minutes", "closed_last_30_days",
        ):
            self.assertIn(key, h_row)

        ins = self.client.get("/api/admin/insights", headers=self._admin())
        self.assertEqual(ins.status_code, 200)
        body = ins.json()
        for k in (
            "total_cases", "unassigned_high_count", "overdue_count", "needs_review_count",
            "sla_compliance_pct", "median_first_response_minutes", "by_band", "by_status",
            "human_vs_ai", "jev", "closed_reason_distribution", "cases_per_day",
        ):
            self.assertIn(k, body)
        self.assertGreaterEqual(body["human_vs_ai"]["overridden_count"], 1)
        self.assertEqual(len(body["cases_per_day"]), 14)

        csv_res = self.client.get("/api/admin/export.csv", headers=self._admin())
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.headers.get("content-type", ""))
        self.assertIn("metric,value", csv_res.text)
        self.assertNotIn(secret_desc, csv_res.text)
        self.assertNotIn(secret_contact, csv_res.text)

        # Export is audit-logged
        audit_rows = self.client.get("/api/audit", headers=self._admin()).json()
        self.assertTrue(any(e["action"] == "admin_insights_exported" for e in audit_rows))

        st = self.client.get("/api/ai/status", headers=self._admin())
        self.assertEqual(st.status_code, 200)
        self.assertIn(st.json()["privacy_mode"], ("Cloud", "Self-hosted decision model"))


if __name__ == "__main__":
    unittest.main()
