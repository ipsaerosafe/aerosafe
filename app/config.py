"""Application settings, driven by environment variables (see .env.example)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Metropolitan France: (lamin, lomin, lamax, lomax)
FRANCE_BBOX = (41.0, -5.5, 51.5, 10.0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "AeroSafe"
    environment: str = "development"
    database_url: str = "sqlite:///./aerosafe.db"

    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 480
    password_hash_iterations: int = 390_000

    seed_supervisor_username: str = "supervisor"
    seed_supervisor_password: str = "supervisor123"
    seed_user_username: str = "user"
    seed_user_password: str = "user123"

    opensky_url: str = "https://opensky-network.org/api/states/all"
    opensky_token_url: str = (
        "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
    )
    opensky_user: str | None = None
    opensky_password: str | None = None
    opensky_client_id: str | None = None
    opensky_client_secret: str | None = None
    opensky_timeout: float = 20.0

    # Cesium ion token for the 3D globe: a public client token, served to
    # the browser on purpose.
    cesium_ion_token: str | None = None

    # Aircraft photos (Planespotters public API). The contact goes in the
    # User-Agent, as their terms of use ask.
    photo_api_url: str = "https://api.planespotters.net/pub/photos/hex"
    photo_api_contact: str | None = None
    photo_timeout: float = 6.0

    auto_ingest: bool = False
    auto_ingest_interval: int = 60

    data_dir: str = "data"
    dataset_file: str = "opensky_states_sample.csv.gz"


@lru_cache
def get_settings() -> Settings:
    return Settings()
