"""Backend configuration loaded strictly from environment variables."""

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BACKEND_DIR / ".env"

# Load backend/.env if present without overriding already-set process env vars
load_dotenv(dotenv_path=ENV_PATH, override=False)


@dataclass(frozen=True)
class Settings:
    """Application settings sourced from backend environment variables."""

    app_name: str
    app_env: str
    supabase_url: str
    supabase_service_role_key: str
    supabase_anon_key: str
    auto_refund_max_amount: float = 500.0
    silent_incident_threshold: int = 4
    clustering_similarity_threshold: float = 0.78
    auth_secret: str = "zendora-hackathon-dev-secret-change-in-production"
    token_ttl_hours: int = 24
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    cors_origin_regex: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3-flash-preview"

    @property
    def gemini_configured(self) -> bool:
        """Return True when a Gemini API key is present."""
        return bool(self.gemini_api_key.strip())

    @property
    def supabase_configured(self) -> bool:
        """Return True when real Supabase URL and service-role key are configured."""
        url = self.supabase_url.strip()
        key = self.supabase_service_role_key.strip()
        if not url or not key:
            return False
        if "your-project-ref" in url or "your-supabase-service-role-key" in key:
            return False
        return url.startswith("https://")


def normalize_supabase_url(raw_url: str) -> str:
    """Normalize a Supabase project URL (accepts with or without trailing /rest/v1)."""
    url = raw_url.strip().rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[: -len("/rest/v1")].rstrip("/")
    return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached backend settings instance."""
    raw_origins = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    )
    origins = tuple(
        o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()
    )
    cors_origin_regex = os.getenv("CORS_ORIGIN_REGEX", "").strip()
    return Settings(
        app_name=os.getenv("APP_NAME", "Zendora API"),
        app_env=os.getenv("APP_ENV", "development"),
        supabase_url=normalize_supabase_url(os.getenv("SUPABASE_URL", "")),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        auth_secret=os.getenv(
            "AUTH_SECRET", "zendora-hackathon-dev-secret-change-in-production"
        ),
        token_ttl_hours=int(os.getenv("TOKEN_TTL_HOURS", "24")),
        cors_origins=origins,
        cors_origin_regex=cors_origin_regex,
        auto_refund_max_amount=float(os.getenv("AUTO_REFUND_MAX_AMOUNT", "500")),
        silent_incident_threshold=int(os.getenv("SILENT_INCIDENT_THRESHOLD", "4")),
        clustering_similarity_threshold=float(
            os.getenv("CLUSTERING_SIMILARITY_THRESHOLD", "0.78")
        ),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3-flash-preview").strip(),
    )
