from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Storage ────────────────────────────────────────────────────────────────
    # "lancedb" = embedded, zero install (Free + Pro tier default)
    # "postgres" = shared PostgreSQL via Docker Compose (Team tier only)
    storage_backend: str = "lancedb"
    lancedb_path: str = "~/.contextpilot/data"
    diskcache_path: str = "~/.contextpilot/cache"

    # ── Team tier only (storage_backend=postgres) ──────────────────────────────
    database_url: str = ""
    redis_url: str = ""

    # ── Embeddings ────────────────────────────────────────────────────────────
    gemini_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    embedding_model: str = "gemini"   # "gemini" | "ollama"
    gemini_embedding_model: str = "text-embedding-004"
    ollama_embedding_model: str = "nomic-embed-text"
    embedding_dimensions: int = 768

    # ── Supabase Auth ─────────────────────────────────────────────────────────
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""

    # ── Stripe billing ────────────────────────────────────────────────────────
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_pro_price_id: str = ""
    stripe_team_price_id: str = ""
    stripe_lifetime_price_id: str = ""

    # ── Cloudflare R2 sync ────────────────────────────────────────────────────
    r2_endpoint: str = ""
    r2_bucket: str = "contextpilot-sync"
    r2_api_token: str = ""

    # ── Retention ─────────────────────────────────────────────────────────────
    free_tier_days: int = 30
    pro_tier_days: int = 0   # 0 = unlimited

    # ── Server ────────────────────────────────────────────────────────────────
    host: str = "127.0.0.1"
    port: int = 7723


settings = Settings()
