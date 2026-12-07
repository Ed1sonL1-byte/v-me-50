"""Serve the catalog update demo and its API on a separate local port."""

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .workflow import Catalog, Preview, UpdateError, discover, display_movie


STATIC = Path(__file__).with_name("static")


@dataclass(frozen=True)
class Settings:
    url: str | None = None
    read_key: str | None = field(default=None, repr=False)
    write_key: str | None = field(default=None, repr=False)
    model: Path | None = None
    original_csv: Path | None = None

    @classmethod
    def from_env(cls):
        model = os.getenv("CATALOG_UPDATE_BGE_MODEL_PATH")
        csv_path = os.getenv("CATALOG_UPDATE_ORIGINAL_CSV")
        return cls(
            url=os.getenv("CATALOG_UPDATE_SUPABASE_URL"),
            read_key=os.getenv("CATALOG_UPDATE_SUPABASE_READ_KEY"),
            write_key=os.getenv("CATALOG_UPDATE_SUPABASE_WRITE_KEY"),
            model=Path(model).expanduser() if model else None,
            original_csv=Path(csv_path).expanduser() if csv_path else None,
        )

    @property
    def can_read(self):
        return bool(self.url and self.read_key)

    @property
    def can_write(self):
        return self.can_read and bool(self.write_key and self.write_key != self.read_key
                                      and not self.write_key.startswith("sb_publishable_"))

    def client(self, *, write=False) -> httpx.Client:
        key = self.write_key if write else self.read_key
        url = httpx.URL(self.url)
        if (url.scheme != "https" and not (url.scheme == "http" and url.host in {"localhost", "127.0.0.1"})) or not url.host:
            raise UpdateError("Set CATALOG_UPDATE_SUPABASE_URL to an HTTPS project URL or a local Supabase URL.", 503)
        if url.path not in ("", "/") or url.query or url.fragment or url.userinfo:
            raise UpdateError("Use the base Supabase project URL in CATALOG_UPDATE_SUPABASE_URL.", 503)
        headers = {"apikey": key}
        if key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {key}"
        return httpx.Client(base_url=self.url.rstrip("/") + "/rest/v1/", headers=headers, timeout=35)


class DiscoveryRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=90)
    limit: Literal[1] = 1


class ImportRequest(BaseModel):
    preview_id: UUID


class VerifyRequest(ImportRequest):
    movie_id: str = Field(pattern=r"^Q[1-9][0-9]*$")


def require_demo_header(x_catalog_update: Literal["local"] = Header()):
    """Browser requests from other origins cannot send this header without CORS."""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="V Me 50 Catalog Update", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    lock = Lock()
    preview_id: UUID | None = None
    latest: Preview | None = None
    browser_action = [Depends(require_demo_header)]

    def acquire():
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Another catalog operation is running. Try again shortly.")

    def preview_movies(run_id: UUID) -> list[dict]:
        if latest is None or run_id != preview_id:
            raise HTTPException(409, "This preview has expired. Discover movies again.")
        return latest.movies

    @app.exception_handler(UpdateError)
    async def update_error(_request: Request, error: UpdateError):
        return JSONResponse(status_code=error.status, content={"detail": str(error)})

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    def status():
        return {"read_configured": settings.can_read, "write_configured": settings.can_write}

    @app.post("/api/discover", dependencies=browser_action)
    def discover_movies(request: DiscoveryRequest):
        nonlocal latest, preview_id
        if not settings.can_read:
            raise HTTPException(503, "Set the catalog update Supabase URL and read key first.")
        acquire()
        try:
            latest = None
            preview_id = None
            with settings.client() as client:
                latest = discover(Catalog(client), days=request.days, limit=request.limit,
                                  model=settings.model, original_csv=settings.original_csv, today=date.today())
            preview_id = uuid4()
            return {"preview_id": preview_id, "start": latest.start, "end": latest.end,
                    "discovered": latest.discovered, "already_in_database": latest.already_in_database,
                    "movies": [display_movie(movie) for movie in latest.movies]}
        finally:
            lock.release()

    @app.post("/api/import", dependencies=browser_action)
    def import_movies(request: ImportRequest):
        if not settings.can_write:
            raise HTTPException(503, "Set a separate Supabase write key for this demo before importing.")
        acquire()
        try:
            movies = preview_movies(request.preview_id)
            if not movies:
                raise HTTPException(409, "This preview contains no movies to import.")
            ids = [movie["movie_id"] for movie in movies]
            with settings.client(write=True) as writer:
                inserted = Catalog(writer).insert(movies)
            with settings.client() as reader:
                visible = Catalog(reader).find(ids)
            return {"movies": [
                {"movie_id": movie_id, "inserted": movie_id in inserted,
                 "visible": movie_id in visible}
                for movie_id in ids
            ]}
        finally:
            lock.release()

    @app.post("/api/verify", dependencies=browser_action)
    def verify_movie(request: VerifyRequest):
        acquire()
        try:
            movie = next((movie for movie in preview_movies(request.preview_id)
                          if movie["movie_id"] == request.movie_id), None)
            if movie is None:
                raise HTTPException(404, "This movie is not in the current preview.")
            with settings.client() as client:
                catalog = Catalog(client)
                if not catalog.find([request.movie_id]):
                    raise HTTPException(409, "This movie is not visible in Supabase yet.")
                rows = catalog.match(movie["embedding"])
            return {"visible": True, "rank": next((index for index, row in enumerate(rows, start=1)
                                                   if row["movie_id"] == request.movie_id), None),
                    "top_matches": [{key: row[key] for key in ("movie_id", "title", "similarity")}
                                    for row in rows]}
        finally:
            lock.release()

    return app


app = create_app()
