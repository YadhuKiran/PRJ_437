"""Deterministic auto-assignment engine.

Rule, in order:
1) Fewest open cases (status in ('new', 'under_review')),
2) If tied, MOST closed ('solved') cases,
3) If still tied, least recently assigned (None first, then oldest timestamp),
4) Then lowest user id.

Eligible staff: role == 'case_handler', is_active == True, is_available == True.
Admins and viewers are never auto-assigned.
"""
from __future__ import annotations

import datetime
from typing import Optional
from sqlalchemy.orm import Session

from .audit import audit
from .lifecycle import record_event
from .models import Report, User


def _sort_key(c: dict) -> tuple:
    last_ts = c.get("last_assigned_at")
    if last_ts is None:
        last_key = (0, 0.0)
    else:
        last_key = (1, last_ts.timestamp() if isinstance(last_ts, datetime.datetime) else float(last_ts))
    return (
        int(c.get("open_count", 0)),
        -int(c.get("closed_count", 0)),
        last_key,
        int(c["id"]),
    )


def pick_assignee(candidates: list[dict]) -> tuple[Optional[dict], str]:
    """Pure function: pick the next assignee and report which tie-break decided it."""
    if not candidates:
        return None, "none"
    ranked = sorted(candidates, key=_sort_key)
    winner = ranked[0]
    if len(ranked) == 1:
        return winner, "none"

    runner = ranked[1]
    if winner["open_count"] != runner["open_count"]:
        return winner, "none"
    if winner["closed_count"] != runner["closed_count"]:
        return winner, "closed_count"
    if winner.get("last_assigned_at") != runner.get("last_assigned_at"):
        return winner, "last_assigned"
    return winner, "id"


def rank_candidates(candidates: list[dict]) -> list[dict]:
    """Return candidates sorted by assignment priority with a human-readable explanation."""
    ranked = sorted(candidates, key=_sort_key)
    out = []
    for idx, c in enumerate(ranked):
        next_c = ranked[idx + 1] if idx + 1 < len(ranked) else None
        tie_break = "none"
        if next_c and c["open_count"] == next_c["open_count"]:
            if c["closed_count"] != next_c["closed_count"]:
                tie_break = "closed_count"
            elif c.get("last_assigned_at") != next_c.get("last_assigned_at"):
                tie_break = "last_assigned"
            else:
                tie_break = "id"
        parts = [f"fewest open cases: {c['open_count']}"]
        if tie_break == "closed_count":
            parts.append(f"tie broken by most solved: {c['closed_count']}")
        elif tie_break == "last_assigned":
            parts.append("tie broken by least recently assigned")
        elif tie_break == "id":
            parts.append(f"tie broken by lowest id: {c['id']}")
        out.append({
            **c,
            "tie_break": tie_break,
            "explanation": "; ".join(parts),
        })
    return out


def _gather_candidates(db: Session, lock_rows: bool = False) -> tuple[list[dict], dict[int, User]]:
    q = db.query(User).filter(
        User.role == "case_handler",
        User.is_active.is_(True),
        User.is_available.is_(True),
    ).order_by(User.id.asc())
    if lock_rows and db.bind is not None and db.bind.dialect.name == "postgresql":
        q = q.with_for_update()
    users = q.all()
    if not users:
        return [], {}

    user_map = {u.id: u for u in users}
    counts: dict[int, dict[str, int]] = {u.id: {"open": 0, "closed": 0} for u in users}
    rows = db.query(Report.assigned_to, Report.status).filter(Report.assigned_to.in_(list(user_map.keys()))).all()
    for uid, st in rows:
        if uid in counts:
            if st == "closed":
                counts[uid]["closed"] += 1
            elif st in ("new", "under_review"):
                counts[uid]["open"] += 1

    candidates = [
        {
            "id": u.id,
            "username": u.username,
            "open_count": counts[u.id]["open"],
            "closed_count": counts[u.id]["closed"],
            "last_assigned_at": u.last_assigned_at,
        }
        for u in users
    ]
    return candidates, user_map


def auto_assign_report(db: Session, report: Report) -> Optional[dict]:
    """Assign an unassigned open report to the best eligible case_handler."""
    if report.assigned_to is not None or report.status == "closed":
        return None
    candidates, user_map = _gather_candidates(db, lock_rows=True)
    winner, tie_break = pick_assignee(candidates)
    if not winner:
        return None

    now = datetime.datetime.utcnow()
    u = user_map[winner["id"]]
    report.assigned_to = u.id
    report.assigned_at = now
    u.last_assigned_at = now
    db.commit()

    meta = {
        "rule": "fewest_open_most_solved",
        "open_count": winner["open_count"],
        "closed_count": winner["closed_count"],
        "tie_break": tie_break,
    }
    record_event(db, report.id, "auto_assigned", actor_id=None, meta=meta)
    audit(
        db,
        "case_auto_assigned",
        report_id=report.id,
        details={"case_id": report.case_id, "assigned_to": u.id, **meta},
    )
    return {"assigned_to": u.id, "username": u.username, **meta}
