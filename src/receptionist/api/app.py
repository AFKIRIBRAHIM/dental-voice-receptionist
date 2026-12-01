"""FastAPI application factory."""

from fastapi import FastAPI

from receptionist.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Tests pass `settings`; otherwise they come from the environment."""
    settings = settings or Settings()
    # The interactive docs are a development aid, not for the public internet.
    docs_url = None if settings.app_env == "production" else "/docs"
    openapi_url = None if settings.app_env == "production" else "/openapi.json"
    app = FastAPI(title="Receptionist", docs_url=docs_url, redoc_url=None, openapi_url=openapi_url)

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Liveness only: it does not check the database."""
        return {"status": "ok"}

    return app
