from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import agents, comparisons, dashboard, evaluations, health, runs
from app.config import get_settings
from app.database.migrations import run_sqlite_migrations
from app.database.seed import seed_database
from app.database.session import Base, SessionLocal, engine
from app.services.execution_service import recover_interrupted_runs


def init_db_and_seed() -> None:
    Base.metadata.create_all(bind=engine)
    if str(engine.url).startswith("sqlite"):
        run_sqlite_migrations(engine)
    db = SessionLocal()
    try:
        seed_database(db)
        recover_interrupted_runs(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db_and_seed()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AgentScope API",
        version="2.0.0",
        description="Agent Run Monitor & Evaluation Dashboard REST API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        msgs = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
            msg = err.get("msg", "Invalid value")
            msgs.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "VALIDATION_ERROR", "message": "; ".join(msgs)}},
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(_request: Request, _exc: Exception):
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected server error occurred.",
                }
            },
        )

    app.include_router(health.router, prefix="/api")
    app.include_router(agents.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(evaluations.router, prefix="/api")
    app.include_router(comparisons.router, prefix="/api")
    app.include_router(dashboard.router, prefix="/api")

    return app


app = create_app()
