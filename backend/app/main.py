"""FastAPI main application."""

import logging
import time
import uuid
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings, STATIC_DIR, CORS_ORIGINS, API_V1_PREFIX
from app.api.v1.router import api_router
from app.services.model_context import CURRENT_REQUEST_ID

logger = logging.getLogger(__name__)


class SPAStaticFiles(StaticFiles):
    """Serve built SPA assets, falling back to index.html for client-side routes."""

    @staticmethod
    def _should_fallback(path: str) -> bool:
        clean = path.replace("\\", "/").strip("/")
        if clean in ("", "."):
            return True
        if clean.startswith(("api/", "assets/", "health", "docs", "openapi.json", "redoc")):
            return False
        return "." not in clean.rsplit("/", 1)[-1]

    async def get_response(self, path: str, scope):
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and self._should_fallback(path):
                return await super().get_response("index.html", scope)
            raise
        if response.status_code == 404 and self._should_fallback(path):
            return await super().get_response("index.html", scope)
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    # Startup
    # Initialize default reference images
    try:
        from app.services import references_service
        references_service.init_default_references()
        print("Default reference images initialized")
    except Exception as e:
        print(f"Warning: Failed to initialize default references: {e}")
    
    # Initialize gallery images
    try:
        from app.services import gallery_images_service
        gallery_images_service.init_gallery_images()
        print("Gallery images initialized")
    except Exception as e:
        print(f"Warning: Failed to initialize gallery images: {e}")

    # Recover durable runs left active by a previous process.
    from app.services.run_manager import get_run_manager
    run_manager = get_run_manager()
    recovered = run_manager.recover_interrupted()
    if recovered:
        logger.warning("Marked %d interrupted run(s) as interrupted after restart", recovered)

    yield
    # Shutdown
    await run_manager.shutdown()
    logger.info("Shutting down LabCanvas API server")


def create_app() -> FastAPI:
    """Application factory."""
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        lifespan=lifespan,
    )

    # Global exception handling middleware — catches ALL unhandled exceptions
    # to prevent the entire server from crashing on a single bad request.
    @app.middleware("http")
    async def global_error_handler(request: Request, call_next):
        start_time = time.time()
        try:
            response = await call_next(request)
            process_time = time.time() - start_time
            response.headers["X-Process-Time"] = str(process_time)
            return response
        except Exception as exc:
            process_time = time.time() - start_time
            logger.error(
                "Unhandled exception in %s %s after %.3fs: %s\n%s",
                request.method,
                request.url.path,
                process_time,
                str(exc),
                traceback.format_exc(),
            )
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "服务暂时不可用，请稍后重试",
                    "type": "internal_server_error",
                },
            )

    # Request logging middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time
        logger.info(
            "%s %s - %d - %.3fs",
            request.method,
            request.url.path,
            response.status_code,
            process_time,
        )
        return response

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API routes
    app.include_router(api_router, prefix=API_V1_PREFIX)

    @app.get("/health")
    async def health_check():
        return {"status": "ok", "version": settings.VERSION}

    @app.get("/api/v1/health")
    async def api_health_check():
        return {"status": "ok", "version": settings.VERSION}

    # Outermost request correlation: propagate request id to gateway logs/ledger.
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = (request.headers.get("x-request-id") or uuid.uuid4().hex[:12]).strip()[:64]
        token = CURRENT_REQUEST_ID.set(request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            CURRENT_REQUEST_ID.reset(token)

    # Static files: /static serves gallery + uploaded assets; / serves the SPA.
    # Deep links such as /editor, /gallery and /settings must return index.html.
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static-files")
    app.mount("/", SPAStaticFiles(directory=str(STATIC_DIR), html=False), name="frontend")

    return app


app = create_app()
