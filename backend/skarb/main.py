"""Application factory. Run with `uvicorn --factory skarb.main:create_app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from skarb import __version__, health
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.migrate import upgrade_database
from skarb.spa import SpaStaticFiles

logger = logging.getLogger(__name__)


def operation_id(route: APIRoute) -> str:
    """Use plain function names, so generated client functions read well."""
    return route.name


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting Skarb %s with data in %s", __version__, settings.data_dir)
        upgrade_database(settings)
        app.state.engine = create_db_engine(settings.database_path)
        yield
        app.state.engine.dispose()

    app = FastAPI(
        title="Skarb",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        generate_unique_id_function=operation_id,
    )

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    app.include_router(api)

    if settings.frontend_dir.is_dir():
        app.mount("/", SpaStaticFiles(directory=settings.frontend_dir, html=True))
    else:
        logger.info("No frontend build in %s, serving the API only", settings.frontend_dir)

    return app
