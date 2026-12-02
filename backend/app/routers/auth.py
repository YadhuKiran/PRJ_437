from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from ..database import get_db
from ..models import User
from ..schemas import RegisterIn, LoginIn, TokenOut
from ..auth import create_user, verify_password, create_token, get_current_user, require_roles, change_password
from ..audit import audit
from ..rate_limit import (
    get_client_ip,
    check_login_allowed,
    record_login_failure,
    record_login_success,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class PasswordChangeIn(BaseModel):
    old_password: str = ""
    new_password: str = ""


class AdminPasswordResetIn(BaseModel):
    username: str
    new_password: str = ""


@router.post("/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    # Bootstrap: first user ever can self-register (becomes admin). Afterwards, admin-only.
    user_count = db.query(User).count()
    if user_count > 0:
        # require admin for subsequent registrations
        from fastapi.security import HTTPBearer  # noqa - keeps import graph simple

        raise HTTPException(status_code=403, detail="Registration is admin-only after bootstrap")
    if body.role not in ("admin", "case_handler", "viewer"):
        raise HTTPException(status_code=400, detail="Invalid role")
    try:
        user = create_user(db, body.username, body.password, body.role or "admin")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit(db, "user_register", actor_id=user.id, actor_role=user.role, details={"username": user.username})
    return TokenOut(access_token=create_token(user), role=user.role, username=user.username)


@router.post("/create-staff", response_model=dict)
def create_staff(body: RegisterIn, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    if body.role not in ("admin", "case_handler", "viewer"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=400, detail="Username exists")
    try:
        user = create_user(db, body.username, body.password, body.role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit(db, "staff_created", actor_id=admin.id, actor_role=admin.role,
          details={"created_username": user.username, "role": user.role})
    return {"username": user.username, "role": user.role}


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = get_client_ip(request)
    check_login_allowed(ip, body.username)
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user):
        record_login_failure(ip, body.username)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    record_login_success(ip, body.username)
    audit(db, "login", actor_id=user.id, actor_role=user.role, details={"username": user.username})
    return TokenOut(access_token=create_token(user), role=user.role, username=user.username)


@router.get("/me", response_model=dict)
def me(user: User = Depends(get_current_user)):
    return {"username": user.username, "role": user.role, "id": user.id}


@router.post("/change-password", response_model=dict)
def change_my_password(body: PasswordChangeIn, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Authenticated password change. Never logs passwords."""
    try:
        # Re-attach to this request's session (get_current_user used its own).
        db_user = db.query(User).filter(User.id == user.id).first()
        if not db_user:
            raise HTTPException(status_code=404, detail="User not found")
        change_password(db, db_user, body.old_password, body.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit(db, "password_changed", actor_id=user.id, actor_role=user.role,
          details={"username": user.username})
    return {"ok": True}


@router.post("/admin/reset-password", response_model=dict)
def admin_reset_password(
    body: AdminPasswordResetIn,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Admin-initiated staff password reset. Never logs passwords."""
    import secrets
    from ..auth import hash_password

    if len(body.new_password or "") < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters")
    target = db.query(User).filter(User.username == body.username).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    salt = secrets.token_hex(16)
    target.salt = salt
    target.password_hash = hash_password(body.new_password, salt)
    db.commit()
    audit(db, "admin_password_reset", actor_id=admin.id, actor_role=admin.role,
          details={"target_username": target.username})
    return {"ok": True, "username": target.username}
