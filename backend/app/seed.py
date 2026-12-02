"""Seed demo users & 8 varied demo cases (dev/demo only - refused when ENV=production).

Run: python -m app.seed (from backend/)
Set SEED_DEMO=1 to create canonical SR-45012 + 7 varied cases (unassigned HIGH,
overdue, assigned with note/referral/messages, needs_review, Hinglish, closed).
Idempotent: reruns skip existing records.
"""
import datetime
import os
from .ai.jev_provider import JevProvider
from .ai.review_rules import evaluate_review_routing
from .auth import create_user
from .config import JEV_MIN_CONFIDENCE, is_production
from .database import Base, SessionLocal, engine, ensure_report_columns, ensure_risk_assessment_columns
from .lifecycle import compute_sla_due, final_band
from .models import CaseEvent, CaseMessage, CaseNote, Referral, Report, RiskAssessment, User
from .risk_engine import calculate_risk

DEMO_CASE_ID = "SR-45012"
DEMO_NARRATIVE = (
    "He hit me yesterday and threatened to kill me. "
    "He keeps checking my phone and follows me."
)

DEMO_CASES = [
    {
        "case_id": DEMO_CASE_ID,
        "reporter_type": "victim",
        "location": "Demo City",
        "incident_date": "yesterday",
        "description": DEMO_NARRATIVE,
        "status": "new",
        "assign": None,
        "overdue": False,
        "with_collab": False,
    },
    {
        "case_id": "SR-45013",
        "reporter_type": "victim",
        "location": "Bengaluru",
        "incident_date": "last night",
        "description": "My husband pointed a knife at me last night and said he would kill me if I left.",
        "status": "under_review",
        "assign": "handler",
        "overdue": True,
        "with_collab": False,
    },
    {
        "case_id": "SR-45014",
        "reporter_type": "victim",
        "location": "Mumbai",
        "incident_date": "2 days ago",
        "description": "He keeps following me after work and checks my phone messages every night.",
        "status": "under_review",
        "assign": "handler",
        "overdue": False,
        "with_collab": True,
        "safe_to_text": True,
        "best_time": "Weekdays 11am-2pm",
    },
    {
        "case_id": "SR-45015",
        "reporter_type": "anonymous",
        "location": "Delhi",
        "incident_date": "today",
        "description": "Unsafe at home, need help.",
        "status": "new",
        "assign": None,
        "overdue": False,
        "with_collab": False,
    },
    {
        "case_id": "SR-45016",
        "reporter_type": "victim",
        "location": "Jaipur",
        "incident_date": "kal raat",
        "description": "Usne mujhe kal raat maara aur jaan se maarne ki dhamki di, chaku dikhaya.",
        "status": "new",
        "assign": None,
        "overdue": False,
        "with_collab": False,
    },
    {
        "case_id": "SR-45017",
        "reporter_type": "third_party",
        "location": "Chennai",
        "incident_date": "last week",
        "description": "Last month he threatened to kill me during a fight. Since then he has been calm.",
        "status": "new",
        "assign": None,
        "overdue": False,
        "with_collab": False,
    },
    {
        "case_id": "SR-45018",
        "reporter_type": "victim",
        "location": "Pune",
        "incident_date": "yesterday",
        "description": "We had a verbal argument yesterday and he shouted at me. I want counselling options.",
        "status": "new",
        "assign": None,
        "overdue": False,
        "with_collab": False,
    },
    {
        "case_id": "SR-45019",
        "reporter_type": "victim",
        "location": "Hyderabad",
        "incident_date": "last month",
        "description": "He shouted at me during an argument last month. Support resources were shared.",
        "status": "closed",
        "closed_reason": "resolved_support_provided",
        "assign": "handler",
        "overdue": False,
        "with_collab": False,
    },
]


def run_seed() -> None:
    if is_production():
        raise RuntimeError("Refusing to seed demo accounts/data when ENV=production")

    Base.metadata.create_all(bind=engine)
    ensure_report_columns()
    ensure_risk_assessment_columns()
    db = SessionLocal()
    try:
        users: dict[str, User] = {}
        for username, password, role in [
            ("admin", "Admin123!", "admin"),
            ("handler", "Handler123!", "case_handler"),
            ("viewer", "Viewer123!", "viewer"),
        ]:
            u = db.query(User).filter(User.username == username).first()
            if not u:
                u = create_user(db, username, password, role)
                print(f"created {username} ({role})")
            else:
                print(f"exists {username}")
            users[username] = u

        if os.getenv("SEED_DEMO") == "1":
            jev = JevProvider()
            now = datetime.datetime.utcnow()
            for spec in DEMO_CASES:
                r = db.query(Report).filter(Report.case_id == spec["case_id"]).first()
                if not r:
                    owner = users.get(spec["assign"]) if spec["assign"] else None
                    created_at = now - datetime.timedelta(hours=6 if spec["overdue"] else 1)
                    r = Report(
                        case_id=spec["case_id"],
                        reporter_type=spec["reporter_type"],
                        contact="",
                        safe_to_text=bool(spec.get("safe_to_text", False)),
                        best_time=spec.get("best_time", ""),
                        location=spec["location"],
                        incident_date=spec["incident_date"],
                        description=spec["description"],
                        status=spec["status"],
                        assigned_to=owner.id if owner else None,
                        assigned_at=created_at if owner else None,
                        closed_reason=spec.get("closed_reason"),
                        closed_at=now if spec["status"] == "closed" else None,
                        created_at=created_at,
                    )
                    db.add(r)
                    db.commit()
                    db.refresh(r)
                    db.add(CaseEvent(report_id=r.id, event_type="created", meta={"case_id": r.case_id}))
                    if owner:
                        db.add(CaseEvent(report_id=r.id, actor_id=owner.id, event_type="claimed", meta={"assigned_to": owner.id}))
                    db.commit()
                    print(f"created demo case {r.case_id} (id={r.id})")
                else:
                    print(f"exists demo case {r.case_id} (id={r.id})")

                ra = db.query(RiskAssessment).filter(RiskAssessment.report_id == r.id).first()
                if not ra:
                    ai = jev.analyze(r.description, reporter_type=r.reporter_type)
                    meta = dict(jev.last_meta)
                    score, level, reasons = calculate_risk(ai)
                    needs_review, review_reasons, attention_flag = evaluate_review_routing(
                        narrative=r.description,
                        jev_source=meta.get("jev_source", "offline"),
                        jev_answers=meta.get("jev_answers", {}),
                        local_immediate_danger=ai.immediate_danger,
                        local_weapon=ai.weapon_mentioned,
                        risk_band=level,
                        ai_available=True,
                        jev_configured=False,
                        min_confidence=JEV_MIN_CONFIDENCE,
                    )
                    ra = RiskAssessment(
                        report_id=r.id,
                        risk_score=score,
                        risk_level=level,
                        abuse_types=ai.abuse_types,
                        threat_indicators={
                            "threat_detected": ai.threat_detected,
                            "weapon_mentioned": ai.weapon_mentioned,
                            "recurring_incident": ai.recurring_incident,
                            "stalking_detected": ai.stalking_detected,
                            "immediate_danger": ai.immediate_danger,
                            "key_indicators": ai.key_indicators,
                            "reasons": reasons,
                        },
                        ai_summary=ai.summary,
                        ai_available=True,
                        ai_generated_at=now,
                        jev_answers=meta.get("jev_answers", {}),
                        jev_model=meta.get("jev_model", "local-rules"),
                        jev_source=meta.get("jev_source", "offline"),
                        jev_latency_ms=0,
                        needs_review=needs_review,
                        review_reasons=review_reasons,
                        attention_flag=attention_flag,
                    )
                    db.add(ra)
                    if spec["overdue"]:
                        r.sla_due_at = now - datetime.timedelta(hours=2)
                    else:
                        r.sla_due_at = compute_sla_due(r.created_at, final_band(ra))
                    db.commit()
                    print(f"created demo analysis {r.case_id}: {score}/100 {level}")

                if spec["with_collab"] and db.query(CaseNote).filter(CaseNote.report_id == r.id).count() == 0:
                    owner = users["handler"]
                    r.first_response_at = now - datetime.timedelta(minutes=20)
                    db.add(CaseNote(report_id=r.id, author_id=owner.id, body="Initial safety check completed via portal."))
                    db.add(Referral(report_id=r.id, type="shelter", organization="Asha Shelter", status="contacted", notes="Space confirmed.", created_by=owner.id))
                    db.add(CaseMessage(report_id=r.id, sender="staff", body="Hello, we have reviewed your report and can share safe shelter options."))
                    db.add(CaseMessage(report_id=r.id, sender="reporter", body="Thank you, please message me here only."))
                    db.add(CaseEvent(report_id=r.id, actor_id=owner.id, event_type="note_added", meta={}))
                    db.add(CaseEvent(report_id=r.id, actor_id=owner.id, event_type="referral_added", meta={"type": "shelter"}))
                    db.add(CaseEvent(report_id=r.id, actor_id=owner.id, event_type="message_sent", meta={}))
                    db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
