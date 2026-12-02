"""Client IP resolution and in-memory rate-limit / timed-lockout helpers (stdlib only).

Note: In-memory state resets on process restart and is per-worker.
"""
import time
from fastapi import HTTPException, Request
from . import config

LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_S = 900.0  # 15 minutes
LOGIN_LOCKOUT_S = 900.0  # 15 minutes timed lockout (never permanent)
LOGIN_IP_FAIL_LIMIT = 15
LOGIN_IP_WINDOW_S = 60.0

_login_fails: dict[tuple[str, str], list[float]] = {}
_login_locks: dict[tuple[str, str], float] = {}
_login_ip_fails: dict[str, list[float]] = {}


def get_client_ip(request: Request) -> str:
    """Return the client IP, trusting X-Forwarded-For only when behind a proxy.

    A reverse proxy appends the connecting IP to the right of X-Forwarded-For.
    Taking ``parts[-TRUSTED_PROXY_HOPS]`` selects the hop added by our proxy
    rather than trusting a client-spoofed leftmost value.
    """
    direct = request.client.host if request.client else "unknown"
    if not config.TRUST_PROXY:
        return direct
    xff = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if not parts:
        return direct
    idx = max(0, len(parts) - config.TRUSTED_PROXY_HOPS)
    return parts[idx]


def check_login_allowed(ip: str, username: str) -> None:
    """Enforce per-IP failed-login rate limit and timed per-(IP, username) lockout."""
    now = time.monotonic()
    ip_fails = [t for t in _login_ip_fails.get(ip, []) if now - t < LOGIN_IP_WINDOW_S]
    _login_ip_fails[ip] = ip_fails
    if len(ip_fails) >= LOGIN_IP_FAIL_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Please wait a minute and try again.",
        )

    key = (ip, (username or "").strip().lower())
    unlock_at = _login_locks.get(key)
    if unlock_at is not None:
        if now < unlock_at:
            raise HTTPException(
                status_code=429,
                detail="Too many failed login attempts. Please wait and try again.",
            )
        _login_locks.pop(key, None)
        _login_fails.pop(key, None)


def record_login_failure(ip: str, username: str) -> None:
    """Record a failed login and trigger a timed lockout after LOGIN_MAX_FAILS."""
    now = time.monotonic()
    ip_fails = [t for t in _login_ip_fails.get(ip, []) if now - t < LOGIN_IP_WINDOW_S]
    ip_fails.append(now)
    _login_ip_fails[ip] = ip_fails

    key = (ip, (username or "").strip().lower())
    fails = [t for t in _login_fails.get(key, []) if now - t < LOGIN_WINDOW_S]
    fails.append(now)
    _login_fails[key] = fails
    if len(fails) >= LOGIN_MAX_FAILS:
        _login_locks[key] = now + LOGIN_LOCKOUT_S


def record_login_success(ip: str, username: str) -> None:
    """Clear failed login tracking for (ip, username) on successful login."""
    key = (ip, (username or "").strip().lower())
    _login_fails.pop(key, None)
    _login_locks.pop(key, None)


def clear_login_limits() -> None:
    """Reset in-memory login rate-limit/lockout state (for tests)."""
    _login_fails.clear()
    _login_locks.clear()
    _login_ip_fails.clear()
