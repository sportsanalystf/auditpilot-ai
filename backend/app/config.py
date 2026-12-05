"""Central configuration. Everything comes from environment variables (see .env.example)."""
from __future__ import annotations

import os
from pathlib import Path

try:  # optional: load backend/.env when present
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except Exception:  # pragma: no cover
    pass

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("AUDITPILOT_DATA_DIR", BACKEND_DIR / "data"))
DB_PATH = Path(os.getenv("AUDITPILOT_DB_PATH", BACKEND_DIR / "auditpilot.db"))
UPLOAD_DIR = DATA_DIR / "uploads"
INDEX_DIR = DATA_DIR / "index"
EXPORT_DIR = DATA_DIR / "exports"
FRONTEND_DIST = Path(os.getenv("AUDITPILOT_FRONTEND_DIST", BACKEND_DIR.parent / "frontend" / "dist"))

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5").strip()
ANTHROPIC_TIMEOUT_S = float(os.getenv("ANTHROPIC_TIMEOUT_S", "300"))
ANTHROPIC_MAX_RETRIES = int(os.getenv("ANTHROPIC_MAX_RETRIES", "3"))
AGENT_MAX_TOKENS = int(os.getenv("AGENT_MAX_TOKENS", "16000"))  # large enough for a batch of findings or a full workpaper

# Agent loop limits
AGENT_MAX_ITERATIONS = int(os.getenv("AGENT_MAX_ITERATIONS", "24"))   # model calls per audit run
AGENT_MAX_TOOL_CALLS = int(os.getenv("AGENT_MAX_TOOL_CALLS", "80"))
SUBAGENT_MAX_ITERATIONS = int(os.getenv("SUBAGENT_MAX_ITERATIONS", "8"))
TOOL_RESULT_MAX_CHARS = int(os.getenv("TOOL_RESULT_MAX_CHARS", "14000"))
PROMPT_CACHING = os.getenv("PROMPT_CACHING", "true").lower() == "true"  # Anthropic prompt caching for the growing agent conversation
REQUIRE_PLAN_APPROVAL = os.getenv("REQUIRE_PLAN_APPROVAL", "true").lower() == "true"

PROMPT_VERSION = "auditpilot-agent-v1.4"

# USD per million tokens (input, output). Claude API list prices checked Nov 2026 on
# platform.claude.com/docs/en/about-claude/pricing. Override with MODEL_PRICING_JSON if they change.
MODEL_PRICING = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
if os.getenv("MODEL_PRICING_JSON"):
    import json

    MODEL_PRICING.update({k: tuple(v) for k, v in json.loads(os.environ["MODEL_PRICING_JSON"]).items()})

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "15")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".csv", ".xlsx", ".docx", ".txt"}

# Modeled ROI defaults (editable in the UI; labeled as assumptions)
ROI_DEFAULTS = {  # a 20-auditor internal audit department, each completing 8 audits a year
    "audits_per_year": 160,
    "workpapers_per_audit": 15,
    "manual_hours_per_workpaper": 2.0,
    "hourly_cost": 56.32,
    "time_saved_pct": 50,
    "subscription_cost": 24000,
    "ai_cost_per_workpaper": 0.40,  # measured: median API cost of a full live audit run (docs/evaluation_results.md)
}


def model_price(model: str) -> tuple[float, float]:
    return MODEL_PRICING.get(model, MODEL_PRICING.get("claude-sonnet-5-5"))


def api_key_configured() -> bool:
    return bool(ANTHROPIC_API_KEY) and not ANTHROPIC_API_KEY.startswith("your_")


def redact(text: str) -> str:
    if ANTHROPIC_API_KEY and ANTHROPIC_API_KEY in text:
        text = text.replace(ANTHROPIC_API_KEY, ANTHROPIC_API_KEY[:7] + "…redacted")
    return text
