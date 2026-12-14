"""Milestone 1 automated tests (run without requiring live network in CI/offline mode)."""

import json
from pathlib import Path
import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings, normalize_supabase_url
from app.db.supabase_client import SupabaseClient
from app.dependencies import get_db
from app.main import app


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_sql_files_exist_and_cover_core_tables() -> None:
    schema_sql = (PROJECT_ROOT / "database" / "01_schema.sql").read_text(encoding="utf-8")
    seed_sql = (PROJECT_ROOT / "database" / "02_seed.sql").read_text(encoding="utf-8")

    required_tables = [
        "system_config",
        "customers",
        "admin_users",
        "categories",
        "products",
        "cart_items",
        "orders",
        "order_items",
        "payments",
        "deliveries",
        "policies",
        "semantic_clusters",
        "incidents",
        "tickets",
        "ticket_messages",
        "cluster_tickets",
        "refunds",
        "human_approval_requests",
        "ai_activity_events",
        "system_events",
        "incident_records",
    ]
    for table in required_tables:
        assert f"CREATE TABLE IF NOT EXISTS public.{table}" in schema_sql
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in schema_sql

    assert "ZND-SKU-001" in seed_sql
    assert "ZND-PAY-B101" in seed_sql
    assert "ZND-PAY-H101" in seed_sql
    assert "ZND-PAY-SIL-04" in seed_sql
    assert "POL-REF-01" in seed_sql


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["platform"] == "Zendora"


def test_health_db_with_mocked_supabase_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        table = request.url.path.split("/")[-1]
        if "count=exact" in request.headers.get("prefer", ""):
            assert request.url.params.get("select") == "*"
            return httpx.Response(
                200,
                json=[{"id": "1"}],
                headers={"content-range": "0-0/5"},
            )
        if table == "products":
            return httpx.Response(
                200,
                json=[{"sku": "ZND-SKU-001", "name": "Zendora Pulse Wireless Headphones", "price": 450.0}],
            )
        return httpx.Response(200, json=[])

    test_settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
        supabase_anon_key="test-anon-key",
        auto_refund_max_amount=500.0,
        silent_incident_threshold=4,
        clustering_similarity_threshold=0.78,
    )
    mock_db = SupabaseClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler),
    )

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.get("/health/db")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "connected"
        assert body["table_counts"]["products"] == 5
        assert body["sample_products"][0]["sku"] == "ZND-SKU-001"
    finally:
        app.dependency_overrides.clear()


def test_settings_placeholder_detection() -> None:
    placeholder = Settings(
        app_name="Zendora API",
        app_env="development",
        supabase_url="https://your-project-ref.supabase.co",
        supabase_service_role_key="your-supabase-service-role-key",
        supabase_anon_key="",
        auto_refund_max_amount=500.0,
        silent_incident_threshold=4,
        clustering_similarity_threshold=0.78,
    )
    assert placeholder.supabase_configured is False


def test_sb_secret_key_omits_bearer_header() -> None:
    secret_settings = Settings(
        app_name="Zendora API",
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_demo_key_123",
        supabase_anon_key="sb_publishable_demo_key",
        auto_refund_max_amount=500.0,
        silent_incident_threshold=4,
        clustering_similarity_threshold=0.78,
    )
    client = SupabaseClient(settings=secret_settings)
    assert client.headers["apikey"] == "sb_secret_demo_key_123"
    assert "Authorization" not in client.headers


def test_normalize_supabase_url_strips_rest_v1() -> None:
    assert normalize_supabase_url("https://abc.supabase.co/rest/v1/") == "https://abc.supabase.co"
    assert normalize_supabase_url("https://abc.supabase.co/rest/v1") == "https://abc.supabase.co"
    assert normalize_supabase_url("https://abc.supabase.co/") == "https://abc.supabase.co"


def test_cors_origin_normalization_and_regex(monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("CORS_ORIGINS", "https://zendora-store.vercel.app/, http://localhost:3000/")
    monkeypatch.setenv("CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app")
    get_settings.cache_clear()
    try:
        s = get_settings()
        assert s.cors_origins == ("https://zendora-store.vercel.app", "http://localhost:3000")
        assert s.cors_origin_regex == r"https://.*\.vercel\.app"
    finally:
        get_settings.cache_clear()
