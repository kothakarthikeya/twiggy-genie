"""FastAPI application entrypoint for Twiggy Genie."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import cart, chat, eval_auth, orders, restaurants, users
from app.config import settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_settings()
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.6.0",
    description="Backend API for Twiggy Genie, an AI-powered food ordering assistant.",
    lifespan=lifespan,
)

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-User-Id"],
)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Simple liveness endpoint."""
    return {"status": "ok", "service": settings.app_name, "environment": settings.environment}


app.include_router(users.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(eval_auth.router)
app.include_router(chat.router)
