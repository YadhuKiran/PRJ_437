"""Dev-only team & synthetic caseload seeder (18 handlers, ~180 cases).

Usage (from backend/):
  DEMO_STAFF_PASSWORD=<password> python -m app.seed_team [--reset]
"""
from __future__ import annotations

import argparse
import datetime
import os
import random
import secrets
import sys

from . import config
from .ai.extractor import persist_extracted_fields
from .ai.jev_provider import JevProvider
from .ai.review_rules import evaluate_review_routing
from .audit import audit
from .auth import create_user, hash_password
from .database import (
    Base,
    SessionLocal,
    engine,
    ensure_report_columns,
    ensure_risk_assessment_columns,
    ensure_user_columns,
)
from .lifecycle import CLOSED_REASONS, compute_sla_due, record_event
from .models import (
    CaseEvent,
    CaseMessage,
    CaseNote,
    CaseTask,
    ConsentRecord,
    InfoRequest,
    Referral,
    Report,
    ReportField,
    ReportRevision,
    RiskAssessment,
    User,
)
from .playbooks import get_playbook_tasks
from .risk_engine import calculate_risk

SEED_HANDLERS = [
    "asha.menon", "ravi.k", "priya.nair", "arjun.singh", "meera.patel", "vikram.rao",
    "kavita.sharma", "suresh.iyer", "neha.verma", "rohit.das", "ananya.roy", "deepak.joshi",
    "sunita.gupta", "kiran.desai", "manish.tiwari", "pooja.kulkarni", "rahul.bose", "divya.kapoor",
]

# Explicit (open, solved) targets per handler:
# Note: first 3 handlers deliberately tie at 3 open cases with 7, 4, 2 solved to demonstrate tie-breaking.
HANDLER_QUOTAS = [
    (3, 7), (3, 4), (3, 2),
    (4, 6), (4, 5), (4, 3),
    (5, 5), (5, 4), (5, 2),
    (6, 4), (6, 3), (6, 2),
    (7, 3), (7, 2), (7, 2),
    (8, 2), (8, 2), (5, 5),
]

NARRATIVES = [
    ("Mumbai", "victim", "Yesterday my husband hit me and threatened to kill me with a knife in Andheri."),
    ("Delhi", "victim", "Kal raat pati ne chaku dikhaya aur jaan se maarne ki dhamki di in Rohini."),
    ("Bengaluru", "victim", "He keeps checking my phone, tracks my location, and waits outside my office in Whitefield."),
    ("Pune", "anonymous", "My partner locked me in the room two days ago and took my salary and bank card in Kothrud."),
    ("Hyderabad", "third_party", "My sister's in-laws in Banjara Hills are harassing her for money and slapping her daily."),
    ("Chennai", "victim", "Last week he threw hot tea at me and warned me not to tell anyone in Adyar."),
    ("Kolkata", "victim", "Ex-husband keeps stalking me near Salt Lake metro and sending threatening messages."),
    ("Jaipur", "victim", "Sasural wale roz gaali dete hain aur kal maara peeta bhi kiya in Malviya Nagar."),
    ("Lucknow", "victim", "He threatened me with a gun last night when I asked for money for our children in Gomti Nagar."),
    ("Ahmedabad", "anonymous", "Partner controls every call I make and isolates me from my parents in Satellite."),
    ("Kochi", "victim", "He choked me during an argument on 12 March and broke my phone in Edappally."),
    ("Chandigarh", "victim", "My brother hits me whenever I try to go to college in Sector 17."),
    ("Bhopal", "third_party", "Neighbour is beating his wife every evening; children are crying and scared in MP Nagar."),
    ("Patna", "victim", "Pati ne danda se maara aur ghar se nikalne ki dhamki di in Kankarbagh."),
    ("Nagpur", "victim", "He followed me from work yesterday and threatened to harm my family in Dharampeth."),
    ("Indore", "anonymous", "Verbal abuse and constant shouting at home for the last month in Vijay Nagar."),
    ("Surat", "victim", "Husband threw a glass bottle at me today; I have a cut on my arm in Vesu."),
    ("Guwahati", "victim", "He took my ID documents and refuses to let me leave the house in Beltola."),
    ("Bhubaneswar", "victim", "Ex-partner showed up outside my hostel with a stick yesterday in Patia."),
    ("Coimbatore", "third_party", "Colleague shared that her husband monitors her phone and threatens her in RS Puram."),
    ("Thiruvananthapuram", "victim", "Recurring pushing and intimidation at home, getting worse every week in Kowdiar."),
    ("Vadodara", "victim", "In-laws locked me out of the house at night last week in Alkapuri."),
    ("Visakhapatnam", "victim", "He threatened to pour acid if I file a complaint in MVP Colony."),
    ("Ranchi", "anonymous", "Daily emotional abuse, insults, and financial control by partner in Lalpur."),
    ("Noida", "victim", "Kal sham ko husband ne thappad maara aur phone tod diya in Sector 18."),
    ("Gurugram", "victim", "He grabbed my throat yesterday and said nobody will help me in DLF Phase 1."),
    ("Mysuru", "victim", "Partner drinks every night and threatens to burn my clothes in Vijayanagar."),
    ("Jodhpur", "victim", "Pati aur sasur paise ke liye pareshan karte hain aur dhamki dete hain in Sardarpura."),
    ("Dehradun", "third_party", "Friend's husband has a pistol at home and threatened her last night on Rajpur Road."),
    ("Madurai", "victim", "He has been stalking my workplace and calling 30 times a day in Anna Nagar."),
    ("Raipur", "victim", "No weapon was used, but he pushed me down the stairs parso in Shankar Nagar."),
    ("Varanasi", "victim", "Husband isolates me from my children and checks all my messages in Lanka."),
]


def _reset_seeded(db) -> int:
    seeded_reports = db.query(Report).filter(Report.case_id.like("SR-8%")).all()
    rids = [r.id for r in seeded_reports]
    if rids:
        for model in (
            ReportField, CaseTask, ConsentRecord, InfoRequest, ReportRevision,
            CaseNote, CaseMessage, Referral, CaseEvent, RiskAssessment,
        ):
            db.query(model).filter(model.report_id.in_(rids)).delete(synchronize_session=False)
        db.query(Report).filter(Report.id.in_(rids)).delete(synchronize_session=False)
    db.query(User).filter(User.username.in_(SEED_HANDLERS)).delete(synchronize_session=False)
    db.commit()
    return len(rids)


def seed_team(db, password: str, reset: bool = False) -> list[dict]:
    if config.is_production():
        raise RuntimeError("seed_team is strictly blocked in ENV=production")
    if not password or len(password) < 8:
        raise RuntimeError("DEMO_STAFF_PASSWORD env var is required (min 8 chars)")

    if reset:
        removed = _reset_seeded(db)
        print(f"Reset removed {removed} seeded demo cases and seeded handlers.")

    users: list[User] = []
    for uname in SEED_HANDLERS:
        u = db.query(User).filter(User.username == uname).first()
        if not u:
            u = create_user(db, uname, password, "case_handler")
            u.is_active = True
            u.is_available = True
            db.commit()
            db.refresh(u)
        users.append(u)

    rng = random.Random(437)
    provider = JevProvider()
    now = datetime.datetime.utcnow()
    case_seq = 80001
    summary = []

    for idx, u in enumerate(users):
        open_target, solved_target = HANDLER_QUOTAS[idx]
        total_for_user = open_target + solved_target
        for j in range(total_for_user):
            cid = f"SR-{case_seq}"
            case_seq += 1
            if db.query(Report).filter(Report.case_id == cid).first():
                continue

            city, rtype, desc = NARRATIVES[(idx * 7 + j) % len(NARRATIVES)]
            created_at = now - datetime.timedelta(days=rng.randint(1, 29), hours=rng.randint(0, 20))
            is_solved = j >= open_target
            status = "closed" if is_solved else ("under_review" if j % 2 == 0 else "new")
            is_anon = rtype == "anonymous"
            t_salt = secrets.token_hex(16)
            rep = Report(
                case_id=cid,
                reporter_type=rtype,
                contact="" if is_anon else f"{uname.split('.')[0]}.{j}@example.test",
                safe_to_call=False if is_anon else (j % 3 == 0),
                safe_to_text=False if is_anon else (j % 2 == 0),
                safe_to_email=False if is_anon else True,
                best_time="" if is_anon else "10am-2pm",
                location=city,
                loc_city=city,
                incident_date="recent",
                description=desc,
                tracking_passphrase_hash=hash_password("amber-cedar-river", t_salt),
                tracking_salt=t_salt,
                status=status,
                assigned_to=u.id,
                assigned_at=created_at + datetime.timedelta(minutes=5),
                first_response_at=(created_at + datetime.timedelta(minutes=rng.randint(15, 180))) if (is_solved or status == "under_review") else None,
                closed_reason=CLOSED_REASONS[j % len(CLOSED_REASONS)] if is_solved else None,
                closed_at=(created_at + datetime.timedelta(days=rng.randint(1, 5))) if is_solved else None,
                created_at=created_at,
            )
            db.add(rep)
            db.flush()

            # Real analysis pipeline
            ai = provider.analyze(desc, reporter_type=rtype)
            meta = provider.last_meta
            score, level, reasons = calculate_risk(ai)
            jev_answers = meta.get("jev_answers", {})
            needs_review, review_reasons, attention_flag = evaluate_review_routing(
                narrative=desc,
                jev_source=meta.get("jev_source", "offline"),
                jev_answers=jev_answers,
                local_immediate_danger=ai.immediate_danger,
                local_weapon=ai.weapon_mentioned,
                risk_band=level,
                ai_available=True,
                jev_configured=bool(config.jev_credentials()[0]),
                min_confidence=config.JEV_MIN_CONFIDENCE,
            )
            # Make a few open cases overdue for dashboard variety
            if not is_solved and j == 0 and idx % 4 == 0:
                rep.sla_due_at = now - datetime.timedelta(hours=4)
                rep.first_response_at = None
            else:
                rep.sla_due_at = compute_sla_due(created_at, level)
            u.last_assigned_at = rep.assigned_at

            db.add(RiskAssessment(
                report_id=rep.id,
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
                ai_generated_at=created_at + datetime.timedelta(minutes=2),
                jev_answers=jev_answers,
                jev_model=meta.get("jev_model"),
                jev_source=meta.get("jev_source", "offline"),
                jev_latency_ms=meta.get("jev_latency_ms", 0),
                needs_review=needs_review,
                review_reasons=review_reasons,
                attention_flag=attention_flag,
            ))
            db.commit()

            persist_extracted_fields(db, rep, jev_answers=jev_answers)
            record_event(db, rep.id, "created", actor_id=None, meta={"case_id": rep.case_id, "reporter_type": rtype})
            record_event(db, rep.id, "auto_assigned", actor_id=None, meta={"rule": "fewest_open_most_solved", "open_count": open_target, "closed_count": solved_target, "tie_break": "none"})
            audit(db, "report_submitted", report_id=rep.id, details={"case_id": rep.case_id, "seeded": True})

            if j == 0:
                db.add(CaseNote(report_id=rep.id, author_id=u.id, body="Initial intake reviewed; checking safe contact window."))
                db.add(Referral(report_id=rep.id, type="counselling", organization="Sakhi Support Centre", status="contacted", notes="Shared helpline.", created_by=u.id))
                db.add(CaseMessage(report_id=rep.id, sender="staff", body="Hello, a caseworker has reviewed your report and is here to help."))
                for t_title in get_playbook_tasks("general")[:3]:
                    db.add(CaseTask(report_id=rep.id, title=t_title, status="done" if is_solved else "todo", created_by=u.id))
                db.commit()

        # Actual DB counts for summary
        u_reports = db.query(Report).filter(Report.assigned_to == u.id).all()
        o_cnt = sum(1 for r in u_reports if r.status != "closed")
        s_cnt = sum(1 for r in u_reports if r.status == "closed")
        summary.append({"handler": u.username, "open": o_cnt, "solved": s_cnt, "total": o_cnt + s_cnt})

    return summary


def main() -> int:
    if config.is_production():
        print("ERROR: seed_team refused in ENV=production", file=sys.stderr)
        return 1

    pw = os.getenv("DEMO_STAFF_PASSWORD", "").strip()
    if not pw:
        print("ERROR: Set DEMO_STAFF_PASSWORD env var before running seed_team.", file=sys.stderr)
        return 1

    parser = argparse.ArgumentParser(description="Seed 18 demo handlers and ~180 cases.")
    parser.add_argument("--reset", action="store_true", help="Remove previously seeded demo handlers/cases first")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    ensure_user_columns()
    ensure_report_columns()
    ensure_risk_assessment_columns()

    db = SessionLocal()
    try:
        rows = seed_team(db, pw, reset=args.reset)
    finally:
        db.close()

    print(f"\nSeeded DEMO_STAFF_PASSWORD={pw} (save this now; not stored in plaintext)\n")
    print(f"{'Handler':<18} {'Open':>6} {'Solved':>8} {'Total':>7}")
    print("-" * 42)
    for row in rows:
        print(f"{row['handler']:<18} {row['open']:>6} {row['solved']:>8} {row['total']:>7}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
