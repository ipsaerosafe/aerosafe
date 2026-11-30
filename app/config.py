"""Application settings, driven by environment variables.

See `.env.example` for the list of variables and their meaning.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Metropolitan France: (lamin, lomin, lamax, lomax)
FRANCE_BBOX = (41.0, -5.5, 51.5, 10.0)


class Settings(BaseSettings):
    """Application settings read from the environment and the `.env` file.

    Each field can be overridden by the environment variable of the same
    name (case-insensitive); unknown variables are ignored.

    Attributes:
        app_name: display name of the application.
        environment: "development" or "production"; production enables the
            insecure-defaults warnings.
        database_url: SQLAlchemy database URL.
        secret_key: key used to sign the JWT access tokens.
        access_token_expire_minutes: lifetime of an access token.
        password_hash_iterations: PBKDF2 iterations for new password hashes.
        seed_supervisor_username: login of the seeded supervisor account.
        seed_supervisor_password: password of the seeded supervisor account.
        seed_user_username: login of the seeded standard user account.
        seed_user_password: password of the seeded standard user account.
        opensky_url: OpenSky `states/all` endpoint.
        opensky_token_url: OpenSky OAuth2 token endpoint.
        opensky_user: legacy basic-auth OpenSky login.
        opensky_password: legacy basic-auth OpenSky password.
        opensky_client_id: OAuth2 client id for OpenSky.
        opensky_client_secret: OAuth2 client secret for OpenSky.
        opensky_timeout: HTTP timeout for OpenSky calls, in seconds.
        cesium_ion_token: public Cesium ion token for the 3D globe.
        photo_api_url: Planespotters photo endpoint (by ICAO24 hex code).
        photo_api_contact: contact added to the photo API User-Agent.
        photo_timeout: HTTP timeout for photo lookups, in seconds.
        auto_ingest: whether to poll OpenSky in the background.
        auto_ingest_interval: delay between two automatic polls, in seconds.
        data_dir: directory holding the offline datasets.
        dataset_file: default dataset file name inside `data_dir`.
    """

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
        "https://auth.opensky-network.org/auth/realms/opensky-network"
        "/protocol/openid-connect/token"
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
    """Return the application settings, loaded once and then cached.

    Returns:
        The shared Settings instance.
    """
    return Settings()
