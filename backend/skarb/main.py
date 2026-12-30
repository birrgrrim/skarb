"""Application factory. Run with `uvicorn --factory skarb.main:create_app`."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.routing import Route

from skarb import __version__
from skarb.api import (
    access_tokens,
    accounts,
    auth,
    backups,
    categories,
    debts,
    directory,
    drafts,
    health,
    investments,
    market,
    reports,
    taxes,
    transactions,
)
from skarb.api.deps import get_user_id
from skarb.auth import LoginLimiter
from skarb.backup import keep_backed_up
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.errors import DomainError, NotFoundError
from skarb.market_sources import MarketSync, keep_market_updated
from skarb.mcp_server import McpEndpoint
from skarb.migrate import current_revision, upgrade_database
from skarb.periods import shift_month
from skarb.quotes import QuoteSync, keep_quotes_updated
from skarb.rates import keep_rates_updated
from skarb.spa import SpaStaticFiles
from skarb.users import ensure_owner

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
        engine = app.state.engine = create_db_engine(settings.database_path)
        with Session(engine) as session, session.begin():
            app.state.owner_id = ensure_owner(session)
        tasks = []
        app.state.quote_sync = QuoteSync(engine) if settings.sync_rates else None
        if settings.sync_rates:
            # In the background, so that starting does not depend on the network.
            tasks.append(asyncio.create_task(keep_rates_updated(engine, settings.rates_start)))
            tasks.append(asyncio.create_task(keep_quotes_updated(app.state.quote_sync)))
            # A year more, since yearly inflation needs the twelve months before.
            market_sync = MarketSync(engine, shift_month(settings.rates_start, -12))
            tasks.append(asyncio.create_task(keep_market_updated(market_sync)))
        if settings.daily_backups:
            revision = current_revision(settings.database_path)
            tasks.append(asyncio.create_task(keep_backed_up(settings, revision)))
        async with mcp.running():
            yield
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        engine.dispose()

    app = FastAPI(
        title="Skarb",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        generate_unique_id_function=operation_id,
    )

    app.state.settings = settings
    app.state.login_limiter = LoginLimiter()

    mcp = McpEndpoint(settings)
    # Not a mount, which would match only "/mcp/".
    app.router.routes.append(Route("/mcp", mcp))

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(auth.router)
    # Everything else needs a login, including routes that do not use the user.
    for router in (
        accounts.router,
        categories.router,
        directory.people_router,
        directory.counterparties_router,
        directory.tags_router,
        transactions.router,
        drafts.router,
        reports.router,
        debts.router,
        taxes.router,
        investments.router,
        market.router,
        backups.router,
        access_tokens.router,
    ):
        api.include_router(router, dependencies=[Depends(get_user_id)])
    app.include_router(api)

    @app.exception_handler(DomainError)
    def show_domain_error(request: Request, error: DomainError) -> JSONResponse:
        status = 404 if isinstance(error, NotFoundError) else 400
        return JSONResponse({"detail": str(error)}, status_code=status)

    if settings.frontend_dir.is_dir():
        app.mount("/", SpaStaticFiles(directory=settings.frontend_dir, html=True))
    else:
        logger.info("No frontend build in %s, serving the API only", settings.frontend_dir)

    return app
