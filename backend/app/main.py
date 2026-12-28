import asyncio
import secrets
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.api.routes import admin, urls, auth, google, password, profile
from app.core.config import settings
from app.db.session import get_db
from app.api.docs import DESCRIPTION, TAGS
from app.services.cleanup import cleanup_loop, purge_expired_links
from app.services.demo import find_demo_user, seed_demo


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(cleanup_loop()) if settings.CLEANUP_ENABLED and not settings.VERCEL else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="URL Shortener",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL.rstrip("/")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# short-lived session cookie used only to hold OAuth state during the Google redirect
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.JWT_KEY,
    max_age=600,
    same_site="lax",
    https_only=settings.COOKIE_SECURE,
)

# Vercel overwrites X-Forwarded-For, so visitors can't fake it (elsewhere uvicorn's --proxy-headers does this)
if settings.VERCEL:
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

# before the routers: the short-link route /{code} would otherwise catch /health
@app.get("/health", tags=["Meta"], summary="Health check", description="200 when the API can reach its database.")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/internal/cleanup", include_in_schema=False)
def cleanup(authorization: str = Header(""), db: Session = Depends(get_db)):
    expected = f"Bearer {settings.CRON_SECRET}"
    if not settings.CRON_SECRET or not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="not authorized")
    if find_demo_user(db):
        seed_demo(db)  # undo whatever visitors did to the shared demo
    return {"deleted": purge_expired_links(db, settings.EXPIRED_LINK_RETENTION_DAYS)}


app.include_router(auth.router)
app.include_router(google.router)
app.include_router(password.router)
app.include_router(profile.router)
app.include_router(admin.router)
app.include_router(urls.router)


@app.get("/", tags=["Meta"], summary="Service status")
def home():
    return {"message": "URL shorener is running 👍"}
