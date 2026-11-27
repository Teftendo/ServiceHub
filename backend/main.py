"""Application entry point: python -m uvicorn backend.main:app --reload."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import APP_NAME
from backend.api.router import router
from backend.core.config import PROJECT_ROOT, Settings
from backend.core.middleware import BodyLimitMiddleware, security_headers
from backend.database import Database

FRONTEND_ROOT = PROJECT_ROOT / "frontend"


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database = Database(config.database_url)
        application.state.database = database
        try:
            database.ping()
            with database.engine.connect() as connection:
                try:
                    revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
                    initialized = connection.scalar(text("SELECT id FROM settings WHERE id = 1"))
                except SQLAlchemyError as error:
                    raise RuntimeError(
                        "Initialize the database: python -m backend.cli init-db"
                    ) from error
                if revision != "0005_viewer" or initialized != 1:
                    raise RuntimeError("Upgrade the database: python -m backend.cli init-db")
            yield
        finally:
            database.dispose()

    application = FastAPI(
        title=APP_NAME,
        version="unversioned",
        description=(
            "Repair service catalogue, inventory, invoices and protected employee workspace."
        ),
        lifespan=lifespan,
    )
    application.state.settings = config
    application.middleware("http")(security_headers)
    application.add_middleware(BodyLimitMiddleware)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=config.allowed_hosts)
    application.include_router(router)
    original_openapi = application.openapi

    def documented_openapi():
        schema = original_openapi()
        for path, operations in schema["paths"].items():
            for method, operation in operations.items():
                if method not in {"post", "put", "patch", "delete"}:
                    continue
                parameters = operation.setdefault("parameters", [])
                names = {item["name"] for item in parameters}
                if "X-ServiceHub-Request" not in names:
                    parameters.append(
                        {
                            "name": "X-ServiceHub-Request",
                            "in": "header",
                            "required": True,
                            "schema": {"type": "string", "default": "1"},
                        }
                    )
                if (
                    path
                    not in {"/api/v1/auth/login", "/api/v1/auth/demo", "/api/v1/public/requests"}
                    and "X-CSRF-Token" not in names
                ):
                    parameters.append(
                        {
                            "name": "X-CSRF-Token",
                            "in": "header",
                            "required": True,
                            "description": "Use csrf_token returned by login or auth/me.",
                            "schema": {"type": "string"},
                        }
                    )
        return schema

    application.openapi = documented_openapi
    application.mount("/static", StaticFiles(directory=FRONTEND_ROOT), name="static")

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "index.html", media_type="text/html")

    @application.get("/request", include_in_schema=False)
    def request_page() -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/request.html", media_type="text/html")

    @application.get("/track", include_in_schema=False)
    def track_page() -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/track.html", media_type="text/html")

    @application.get("/login", include_in_schema=False)
    def login_page() -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/login.html", media_type="text/html")

    @application.get("/staff", include_in_schema=False)
    def staff_page() -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.get("/staff/repairs/{repair_id}", include_in_schema=False)
    def repair_page(repair_id: int) -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.get("/staff/customers/{customer_id}", include_in_schema=False)
    def customer_page(customer_id: int) -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.get("/staff/parts/{part_id}", include_in_schema=False)
    def part_page(part_id: int) -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.get("/staff/suppliers/{supplier_id}", include_in_schema=False)
    def supplier_page(supplier_id: int) -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.get("/staff/invoices/{invoice_id}", include_in_schema=False)
    def invoice_page(invoice_id: int) -> FileResponse:
        return FileResponse(FRONTEND_ROOT / "pages/staff.html", media_type="text/html")

    @application.exception_handler(SQLAlchemyError)
    async def database_error(_request, _error):
        return JSONResponse(
            {"detail": "The database is temporarily unavailable. Please try again."},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request, error):
        # Never echo submitted values, including passwords, in validation responses.
        errors = [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]
        return JSONResponse(
            {"detail": errors}, status_code=422, headers={"Cache-Control": "no-store"}
        )

    return application


app = create_app()
