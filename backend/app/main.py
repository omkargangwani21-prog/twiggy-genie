from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import RequestBodyLimitMiddleware
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.gzip import GZipMiddleware

from backend.app.commerce import Commerce
from backend.app.contract import EvalProfile
from backend.app.db import dishes, make_engine, restaurants
from backend.app.identity import ISSUE_WINDOW, CatalogUnavailable, EvalRateLimit, issue_eval_token
from backend.app.mcp_api import make_mcp_service


class EvalBodyLimit(RequestBodyLimitMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == "/api/eval/token":
            await super().__call__(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def create_app(engine=None, now=None):
    owns_engine = engine is None
    engine = make_engine() if owns_engine else engine
    commerce = Commerce(engine, now)
    mcp_server, mcp_transport = make_mcp_service(commerce)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            async with mcp_server.session_manager.run():
                yield
        finally:
            if owns_engine:
                engine.dispose()

    app = FastAPI(title="Twiggy Genie", version="0.1.0", lifespan=lifespan, redirect_slashes=False)
    app.add_middleware(EvalBodyLimit, max_body_size=8 * 1024)
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        try:
            with engine.connect() as connection:
                if (connection.scalar(select(func.count()).select_from(restaurants)) != 120
                    or connection.scalar(select(func.count()).select_from(dishes)) != 3000):
                    raise CatalogUnavailable
        except (SQLAlchemyError, CatalogUnavailable):
            raise HTTPException(503, "The catalogue is not ready.") from None
        return {"status": "ready"}

    @app.post("/api/eval/token")
    def eval_token(profile: EvalProfile, request: Request):
        client = request.client.host if request.client else "unknown"
        try:
            raw = issue_eval_token(engine, profile, client, commerce.now())
        except EvalRateLimit:
            raise HTTPException(429, "Wait before requesting another evaluator token.",
                                headers={"Retry-After": str(ISSUE_WINDOW)}) from None
        except (SQLAlchemyError, CatalogUnavailable):
            raise HTTPException(503, "Evaluator identity is unavailable.") from None
        return JSONResponse({"token": raw}, headers={"Cache-Control": "no-store"})

    app.mount("/", mcp_transport, name="mcp")
    return app


app = create_app()
