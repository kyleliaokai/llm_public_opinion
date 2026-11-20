from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield

    app = FastAPI(title="舆情多智能体研判平台", lifespan=lifespan)
    app.state.settings = settings

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
