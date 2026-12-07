"""Discover new movies and insert them without changing existing catalog rows."""

import csv
import math
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx

from scripts.preview_wikimedia_movies import (
    ROOT,
    USER_AGENT,
    WIKIDATA,
    add_embeddings,
    api,
    discover_movie_ids,
    prepare_movie,
    release_window_entities,
)


MOVIE_FIELDS = (
    "movie_id", "title", "release_year", "plot", "genres", "actors", "directors",
    "runtime_minutes", "source_url", "dataset_revision",
)
DB_SUMMARY = "movie_id,title,release_year,source_url"
QID = re.compile(r"Q[1-9][0-9]*")


class UpdateError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class Catalog:
    def __init__(self, client: httpx.Client):
        self.client = client

    def _request(self, method: str, path: str, **options) -> list[dict]:
        try:
            response = self.client.request(method, path, **options)
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError("Expected movie records.")
            return rows
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise UpdateError("Supabase denied the request. Check this demo's database key and permissions.") from exc
            if exc.response.status_code == 507:
                raise UpdateError("Supabase reported insufficient storage. Check the test project's database usage.") from exc
            raise UpdateError(f"Supabase returned HTTP {exc.response.status_code}.") from exc
        except (httpx.RequestError, ValueError) as exc:
            raise UpdateError("Could not read the Supabase response. Check that the database is running.") from exc

    def find(self, ids: list[str]) -> dict[str, dict]:
        if not ids:
            return {}
        if not all(QID.fullmatch(movie_id) for movie_id in ids):
            raise UpdateError("A candidate had an invalid Wikidata movie ID.")
        rows = self._request("GET", "movies", params={
            "select": DB_SUMMARY, "movie_id": "in.(" + ",".join(ids) + ")",
        })
        return {row["movie_id"]: row for row in rows}

    def insert(self, movies: list[dict]) -> set[str]:
        if len(movies) != 1:
            raise UpdateError("Each catalog update requires exactly one movie.", 400)
        rows = []
        for movie in movies:
            vector = movie["embedding"]
            if len(vector) != 1024 or not all(math.isfinite(value) for value in vector):
                raise UpdateError("An invalid BGE-M3 vector reached the import step.")
            record = {field: movie[field] for field in MOVIE_FIELDS}
            record["embedding"] = "[" + ",".join(format(value, ".8g") for value in vector) + "]"
            rows.append(record)
        returned = self._request("POST", "movies", json=rows, params={
            "on_conflict": "movie_id", "select": DB_SUMMARY,
        }, headers={"Prefer": "resolution=ignore-duplicates,return=representation"})
        return {row["movie_id"] for row in returned}

    def match(self, vector: list[float]) -> list[dict]:
        return self._request("POST", "rpc/match_movies", json={
            "query_embedding": vector, "match_count": 5,
        })


@dataclass
class Preview:
    start: date
    end: date
    discovered: int
    already_in_database: int
    movies: list[dict]


def _original_catalog_ids(path: Path | None) -> set[tuple[str, str]]:
    """Collect optional external IDs from the pinned CSV, once per preview."""
    if path is None:
        return set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        table = csv.DictReader(source)
        if not {"tmdb_id", "imdb_id"}.issubset(table.fieldnames or []):
            raise ValueError("The catalog CSV lacks IMDb or TMDB ID columns.")
        return {
            (field, value)
            for row in table
            for field in ("tmdb_id", "imdb_id")
            if (value := (row[field] or "").strip().removesuffix(".0"))
        }


def _model_snapshot(path: Path | None) -> Path:
    if path is None:
        cache = ROOT / "Data" / "huggingface-cache" / "hub" / "models--BAAI--bge-m3"
        ref = cache / "refs" / "main"
        if ref.is_file():
            path = cache / "snapshots" / ref.read_text().strip()
    if path is None or not path.is_dir():
        raise UpdateError("Set CATALOG_UPDATE_BGE_MODEL_PATH to a local BAAI/bge-m3 model directory.", 503)
    return path


def discover(catalog: Catalog, *, days: int, limit: int, model: Path | None,
             original_csv: Path | None, today: date) -> Preview:
    start = today - timedelta(days=days - 1)
    try:
        known_external = _original_catalog_ids(original_csv)
    except (OSError, ValueError) as exc:
        raise UpdateError("Could not read the optional pinned catalog CSV. Check CATALOG_UPDATE_ORIGINAL_CSV.", 503) from exc

    movies = []
    known = set()
    try:
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=25, follow_redirects=True) as client:
            candidate_ids = list(dict.fromkeys(discover_movie_ids(client, start, today)))
            if candidate_ids:
                entities = api(client, WIKIDATA, action="wbgetentities", ids="|".join(candidate_ids),
                               redirects="yes", props="info|labels|claims|sitelinks", languages="en",
                               sitefilter="enwiki")["entities"]
                candidates = release_window_entities(entities.values(), start, today)
                known = set(catalog.find([entity["id"] for entity in candidates]))
                seen = set(known)
                for entity in candidates:
                    movie = prepare_movie(client, entity, seen, known_external)
                    if movie is not None:
                        movies.append(movie)
                    if len(movies) == limit:
                        break
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise UpdateError("Could not prepare records from Wikimedia. Try discovery again.") from exc

    if movies:
        snapshot = _model_snapshot(model)
        try:
            add_embeddings(movies, snapshot)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise UpdateError("BGE-M3 could not encode these plots. Check the local model and Python dependencies.", 503) from exc
    return Preview(start, today, len(candidate_ids), len(known), movies)


def display_movie(movie: dict) -> dict:
    return {
        **{key: movie[key] for key in MOVIE_FIELDS if key != "dataset_revision"},
        "provenance": movie["provenance"],
        "embedding_dimensions": len(movie["embedding"]),
    }
