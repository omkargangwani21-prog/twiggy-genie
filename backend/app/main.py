import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import anyio
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import RequestBodyLimitMiddleware
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.gzip import GZipMiddleware

from backend.app.agent import AgentWorker
from backend.app.commerce import Commerce
from backend.app.contract import CommerceError, EvalProfile, EvalToken
from backend.app.db import dishes, make_engine, restaurants
from backend.app.deployment import validate_production
from backend.app.identity import ISSUE_WINDOW, CatalogUnavailable, EvalRateLimit, issue_eval_token
from backend.app.inference import InferenceGate
from backend.app.mcp_api import make_mcp_service
from backend.app.groq import GroqAdapter, configured_adapter as groq_adapter
from backend.app.nebius import NebiusAdapter, configured_adapter as nebius_adapter
from backend.app.web_routes import router as web_router
from backend.app.web_tables import web_sessions


class ApiBoundary(RequestBodyLimitMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex.encode()

        async def api_headers(message):
            if message["type"] == "http.response.start":
                headers = [(key, value) for key, value in message["headers"] if key != b"cache-control"]
                message["headers"] = [*headers, (b"cache-control", b"no-store"), (b"x-request-id", request_id)]
            await send(message)

        if scope["method"] in {"POST", "PATCH", "PUT", "DELETE"}:
            await super().__call__(scope, receive, api_headers)
        else:
            await self.app(scope, receive, api_headers)


def create_app(engine=None, now=None, *, intent_adapter=None, inference_enabled=False, mcp_transport_override=None):
    owns_engine = engine is None
    if owns_engine:
        validate_production()
    engine = make_engine() if owns_engine else engine
    migration_config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
    migration_heads = set(ScriptDirectory.from_config(migration_config).get_heads())
    commerce = Commerce(engine, now)
    mcp_server, mcp_transport = make_mcp_service(commerce)

    @asynccontextmanager
    async def lifespan(current_app):
        try:
            if owns_engine and os.getenv("TWIGGY_BOOTSTRAP_CATALOGUE") == "1":
                # Reuse the server's imports and connection pool. Startup must fail
                # before the ledger or any HTTP route if migration or seeding fails.
                from backend.app.bootstrap import bootstrap_catalogue
                print(json.dumps(bootstrap_catalogue(engine)), flush=True)
            if owns_engine and isinstance(intent_adapter, NebiusAdapter):
                intent_adapter.initialize_production_ledger(engine, commerce.now())
            async with mcp_server.session_manager.run(), anyio.create_task_group() as jobs:
                current_app.state.jobs = jobs
                yield
        finally:
            if owns_engine:
                engine.dispose()

    app = FastAPI(title="Twiggy Genie", version="0.1.0", lifespan=lifespan, redirect_slashes=False)
    app.add_middleware(ApiBoundary, max_body_size=8 * 1024)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.state.commerce = commerce
    app.state.agent = AgentWorker(
        engine, commerce.now, InferenceGate(engine, commerce.now, intent_adapter, enabled=inference_enabled),
        transport=mcp_transport_override,
    )

    @app.exception_handler(RequestValidationError)
    async def redact_invalid_request(_request, error):
        fields = [{"loc": item["loc"][:1], "type": item["type"]} for item in error.errors()]
        detail = "Request did not match the schema."
        if _request.url.path == "/api/auth/signup":
            messages = {"email": "Enter a valid email address.",
                        "password": "Use 8–128 characters. Remove spaces from both ends.",
                        "profile": "Check your city, diet, allergens and order limit."}
            detail = next((messages[k] for e in error.errors() for k in e["loc"][1:2] if k in messages), detail)
        return JSONResponse({"detail": detail, "errors": fields}, status_code=422)

    @app.exception_handler(CommerceError)
    async def commerce_failure(_request, error):
        code = error.result.error.code
        status = 404 if code.endswith("_NOT_FOUND") else 409
        return JSONResponse(error.result.model_dump(mode="json"), status_code=status)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        try:
            with engine.connect() as connection:
                if (set(MigrationContext.configure(connection).get_current_heads()) != migration_heads
                    or connection.scalar(select(func.count()).select_from(restaurants)) != 120
                    or connection.scalar(select(func.count()).select_from(dishes)) != 3000):
                    raise CatalogUnavailable
                connection.execute(select(web_sessions.c.digest).limit(1))
        except (SQLAlchemyError, CatalogUnavailable):
            raise HTTPException(503, "The catalogue is not ready.") from None
        return {"status": "ready"}

    @app.post("/api/eval/token", response_model=EvalToken)
    def eval_token(profile: EvalProfile, request: Request) -> EvalToken:
        client = request.client.host if request.client else "unknown"
        try:
            raw = issue_eval_token(engine, profile, client, commerce.now())
        except EvalRateLimit:
            raise HTTPException(429, "Wait before requesting another evaluator token.",
                                headers={"Retry-After": str(ISSUE_WINDOW)}) from None
        except (SQLAlchemyError, CatalogUnavailable):
            raise HTTPException(503, "Evaluator identity is unavailable.") from None
        return EvalToken(token=raw)

    app.include_router(web_router)

    @app.get("/api/capabilities")
    def capabilities():
        mode = getattr(intent_adapter, "mode", "off") if inference_enabled else "off"
        if mode == "live" and not app.state.agent.inference.available():
            mode = "off"
        if mode == "live" and isinstance(intent_adapter, GroqAdapter):
            mode = "groq-free"
        return {"inference": mode}

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (dist / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(dist / "index.html", headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": (
                    "default-src 'self'; base-uri 'none'; object-src 'none'; "
                    "frame-ancestors 'none'; form-action 'self'"
                ),
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            })

        app.mount("/assets", StaticFiles(directory=dist / "assets"))

    app.mount("/", mcp_transport, name="mcp")
    return app


def configured_adapter():
    # Both factories require an exact, mutually exclusive provider selection.
    return nebius_adapter() or groq_adapter()


adapter = configured_adapter()
app = create_app(intent_adapter=adapter, inference_enabled=adapter is not None)
