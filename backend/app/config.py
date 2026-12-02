"""Central configuration. Reads env, never hardcodes secrets."""
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dv_reports.db")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-secret-change-me")
JWT_EXPIRES_MINUTES = int(os.getenv("JWT_EXPIRES_MINUTES", "480"))
# Default to Jev (cloud decision model). Offline-safe: without a key the
# provider returns local extraction so the Replit demo never breaks.
AI_PROVIDER = os.getenv("AI_PROVIDER", "jev").lower()  # jev | mock | llm

LLM_API_URL = os.getenv("LLM_API_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# Jev decision layer (TypeSafe System One, hosted - NOT open source).
# Two hosts, same contract (verified Sept 2026):
#   TypeSafe (early-access key): POST https://api.typesafe.ai/v1/systemone
#       key from tokenra.io -> TYPESAFE_API_KEY / JEV_API_KEY, "sk-..." prefix
#   Jev-agent mirror (free key): POST https://jev-agent.com/api/v1/systemone
#       free key from https://jev-agent.com/api-access -> JEV_AGENT_KEY, "jv_live_..." prefix
# Leave all keys empty on Replit for the offline-safe demo path.
# If JEV_API_URL is set explicitly it always wins; otherwise the host is
# auto-selected from the key prefix.
JEV_API_KEY = os.getenv("JEV_API_KEY", "") or os.getenv("TYPESAFE_API_KEY", "")
JEV_AGENT_KEY = os.getenv("JEV_AGENT_KEY", "")
JEV_API_URL = os.getenv("JEV_API_URL", "") or os.getenv("JEV_AGENT_URL", "")
JEV_MODEL = os.getenv("JEV_MODEL", "jev-latest")
JEV_MIN_CONFIDENCE = float(os.getenv("JEV_MIN_CONFIDENCE", "0.6"))

TYPESAFE_HOST = "https://api.typesafe.ai/v1/systemone"
JEV_AGENT_HOST = "https://jev-agent.com/api/v1/systemone"
JEV_AI_HOST = "https://jev-ai.org/api/v1/systemone/"
OPENCODE_ZEN_HOST = "https://opencode.ai/zen/v1/chat/completions"
GROQ_CHAT_HOST = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


def groq_credentials() -> tuple[str, str]:
    """Return (groq_key, groq_model) if configured."""
    key = os.getenv("GROQ_API_KEY", "") or GROQ_API_KEY
    if not key:
        llm_k = os.getenv("LLM_API_KEY", "")
        if llm_k.startswith("gsk_"):
            key = llm_k
    model = os.getenv("GROQ_MODEL", "") or GROQ_MODEL
    return key, model


def jev_credentials() -> tuple[str, str]:
    """Return (effective_key, effective_host). Never logs the key."""
    api_key = os.getenv("JEV_API_KEY", "") or os.getenv("TYPESAFE_API_KEY", "") or JEV_API_KEY
    agent_key = os.getenv("JEV_AGENT_KEY", "") or JEV_AGENT_KEY
    key = api_key or agent_key or os.getenv("OPENROUTER_API_KEY", "")
    url = os.getenv("JEV_API_URL", "") or os.getenv("JEV_AGENT_URL", "") or JEV_API_URL
    if not url:
        if key.startswith("sk-jev-"):
            url = JEV_AI_HOST
        elif key.startswith("gsk_"):
            url = GROQ_CHAT_HOST
        elif key.startswith("oc_sk_"):
            url = OPENCODE_ZEN_HOST
        elif (agent_key or key.startswith("jv_live_")) and not api_key:
            url = JEV_AGENT_HOST
        else:
            url = TYPESAFE_HOST
    return key, url


def is_dev_secret() -> bool:
    secret = os.getenv("JWT_SECRET", JWT_SECRET)
    return secret in ("dev-only-secret-change-me", "change-me-to-a-long-random-secret", "")


ENV = os.getenv("ENV", "development").strip().lower()


def is_production() -> bool:
    return os.getenv("ENV", ENV).strip().lower() in ("prod", "production")


def validate_prod_config(db=None) -> None:
    """Fail fast in production if unsafe demo defaults are active."""
    if not is_production():
        return
    secret = os.getenv("JWT_SECRET", JWT_SECRET)
    if is_dev_secret() or len(secret) < 32:
        raise RuntimeError("ENV=production requires a non-default JWT_SECRET (>= 32 chars)")
    if os.getenv("SEED_DEMO", "") == "1":
        raise RuntimeError("ENV=production refuses SEED_DEMO=1")
    from .crypto import validate_encryption_key

    validate_encryption_key()
    if db is not None:
        from .models import User
        from .auth import verify_password

        for username, default_pw in (
            ("admin", "Admin123!"),
            ("handler", "Handler123!"),
            ("viewer", "Viewer123!"),
        ):
            user = db.query(User).filter(User.username == username).first()
            if user and verify_password(default_pw, user):
                raise RuntimeError(f"ENV=production refuses default credentials for '{username}'")


TRUST_PROXY = os.getenv("TRUST_PROXY", "").lower() in ("1", "true", "yes")
TRUSTED_PROXY_HOPS = max(1, int(os.getenv("TRUSTED_PROXY_HOPS", "1")))
RETENTION_DAYS = max(0, int(os.getenv("RETENTION_DAYS", "0")))
SLA_HIGH_HOURS = max(1, int(os.getenv("SLA_HIGH_HOURS", "2")))
SLA_MEDIUM_HOURS = max(1, int(os.getenv("SLA_MEDIUM_HOURS", "24")))
SLA_LOW_HOURS = max(1, int(os.getenv("SLA_LOW_HOURS", "72")))
