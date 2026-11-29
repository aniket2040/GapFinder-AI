from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.core.config import settings
from app.core.security_headers import SecurityHeadersMiddleware
from app.db.session import init_db
from app.db import models as _models
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.gapfinder import (
    router as gapfinder_router,
    parse_syllabus,
    map_pyq,
    topic_map,
    gap_report,
    latest_revision_plan,
    progress,
    class_gaps,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    await init_db()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

# Set up CORS — origins driven from env for multi-environment support
origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # Do NOT expose raw exception message to clients in production
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again later."},
        headers={"Access-Control-Allow-Origin": "*"},
    )


app.include_router(auth_router,       prefix=f"{settings.API_V1_STR}/auth",       tags=["auth"])
app.include_router(documents_router,  prefix=f"{settings.API_V1_STR}/documents",  tags=["documents"])
app.include_router(gapfinder_router, prefix=f"{settings.API_V1_STR}/gapfinder", tags=["gapfinder"])
app.add_api_route(f"{settings.API_V1_STR}/syllabus/parse", parse_syllabus, methods=["POST"])
app.add_api_route(f"{settings.API_V1_STR}/pyq/map", map_pyq, methods=["POST"])
app.add_api_route(f"{settings.API_V1_STR}/topics/map", topic_map, methods=["GET"])
app.add_api_route(f"{settings.API_V1_STR}/gap-report", gap_report, methods=["GET"])
app.add_api_route(f"{settings.API_V1_STR}/revision-plan", latest_revision_plan, methods=["GET"])
app.add_api_route(f"{settings.API_V1_STR}/analytics/progress", progress, methods=["GET"])
app.add_api_route(f"{settings.API_V1_STR}/analytics/class-gaps", class_gaps, methods=["GET"])


@app.get("/")
async def root():
    return {"message": "Welcome to GapFinder AI API!"}
