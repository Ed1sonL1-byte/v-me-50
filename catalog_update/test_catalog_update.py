"""Cover the discovery, insert-only retry, and verification workflow."""

import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from scripts import preview_wikimedia_movies

from . import workflow
from .app import Settings, create_app


LOCAL = {"X-Catalog-Update": "local"}
NEW = "Q200"
OLD = "Q201"
EXISTING = "Q202"
SECOND_NEW = "Q199"


def wikidata_movie(qid, title, release):
    return {
        "id": qid,
        "sitelinks": {"enwiki": {"title": title}},
        "labels": {"en": {"value": title}},
        "claims": {"P577": [{"rank": "normal", "mainsnak": {
            "datavalue": {"value": {"time": f"+{release}T00:00:00Z", "precision": 11}},
        }}]},
    }


@pytest.fixture
def demo(monkeypatch, tmp_path):
    today = date.today()
    records = {EXISTING: {"movie_id": EXISTING, "title": "In the catalog"}}
    requests = []

    def wikimedia(_client, _url, **params):
        if params["action"] == "wbgetentities":
            return {"entities": {
                NEW: wikidata_movie(NEW, "New Film", today),
                OLD: wikidata_movie(OLD, "Old Film", today - timedelta(days=365)),
                EXISTING: wikidata_movie(EXISTING, "In the catalog", today),
                SECOND_NEW: wikidata_movie(SECOND_NEW, "Another new film", today),
            }}
        if params.get("page") == "New Film":
            return {"parse": {"sections": [{"line": "Plot", "index": 2}], "revid": 31}}
        assert params["oldid"] == 31
        return {"parse": {"text": "<p>Two friends explore a city.<sup>[1]</sup></p>"}}

    def supabase(request):
        requests.append(request)
        if request.url.path.endswith("/rpc/match_movies"):
            assert request.headers["apikey"] == "sb_publishable_for_test"
            assert len(json.loads(request.content)["query_embedding"]) == 1024
            return httpx.Response(200, json=[{**records[NEW], "similarity": 1.0}])
        assert request.url.path == "/rest/v1/movies"
        if request.method == "GET":
            assert request.headers["apikey"] == "sb_publishable_for_test"
            matched = request.url.params["movie_id"].removeprefix("in.(").removesuffix(")").split(",")
            return httpx.Response(200, json=[records[qid] for qid in matched if qid in records])
        assert request.headers["apikey"] == "sb_secret_for_test"
        assert request.url.params["on_conflict"] == "movie_id"
        assert request.headers["Prefer"] == "resolution=ignore-duplicates,return=representation"
        submitted, = json.loads(request.content)
        assert set(submitted) == {*workflow.MOVIE_FIELDS, "embedding"}
        assert len(json.loads(submitted["embedding"])) == 1024
        if NEW in records:
            return httpx.Response(201, json=[])
        records[NEW] = submitted
        return httpx.Response(201, json=[submitted])

    real_client = Settings.client

    def test_client(settings, *, write=False):
        with real_client(settings, write=write) as client:
            return httpx.Client(base_url=client.base_url, headers=client.headers,
                                transport=httpx.MockTransport(supabase))

    def encode(movies, _snapshot):
        assert [movie["movie_id"] for movie in movies] == [NEW]
        movies[0]["embedding"] = [1.0, *([0.0] * 1023)]

    monkeypatch.setattr(workflow, "discover_movie_ids", lambda *_: [NEW, OLD, EXISTING, SECOND_NEW])
    monkeypatch.setattr(workflow, "api", wikimedia)
    monkeypatch.setattr(preview_wikimedia_movies, "api", wikimedia)
    monkeypatch.setattr(workflow, "add_embeddings", encode)
    monkeypatch.setattr(Settings, "client", test_client)
    settings = Settings("https://supabase.test", "sb_publishable_for_test", "sb_secret_for_test", model=tmp_path)
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        yield client, records, requests


def test_preview_import_retry_and_search(demo):
    client, records, requests = demo
    assert client.get("/").status_code == 200
    assert client.get("/assets/app.js").status_code == 200
    response = client.post("/api/discover", json={}, headers=LOCAL)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["discovered"] == 4
    assert preview["already_in_database"] == 1
    movie, = preview["movies"]
    assert movie["movie_id"] == NEW
    assert movie["plot"] == "Two friends explore a city."
    assert "PermanentLink/31" in movie["source_url"]
    assert movie["embedding_dimensions"] == 1024
    assert "embedding" not in movie
    assert NEW not in records and all(request.method == "GET" for request in requests)

    run = {"preview_id": preview["preview_id"]}
    assert client.post("/api/verify", json={**run, "movie_id": NEW}, headers=LOCAL).status_code == 409
    assert client.post("/api/import", json=run, headers=LOCAL).json()["movies"] == [
        {"movie_id": NEW, "inserted": True, "visible": True},
    ]
    records[NEW]["title"] = "Keep the existing title"
    assert client.post("/api/import", json=run, headers=LOCAL).json()["movies"] == [
        {"movie_id": NEW, "inserted": False, "visible": True},
    ]
    verify = client.post("/api/verify", json={**run, "movie_id": NEW}, headers=LOCAL)
    assert verify.json() == {"visible": True, "rank": 1, "top_matches": [
        {"movie_id": NEW, "title": "Keep the existing title", "similarity": 1.0},
    ]}


def test_import_rejects_missing_header_stale_preview_and_read_only_mode(demo):
    client, _, requests = demo
    run = {"preview_id": "c6d58451-77cb-4474-884f-764291244964"}
    assert client.post("/api/import", json=run).status_code == 422
    assert client.post("/api/import", json=run, headers=LOCAL).status_code == 409
    assert client.post("/api/discover", json={"limit": 2}, headers=LOCAL).status_code == 422
    assert requests == []

    settings = Settings("https://supabase.test", "sb_publishable_for_test")
    with TestClient(create_app(settings), base_url="http://localhost") as read_only:
        assert read_only.get("/api/status").json() == {"read_configured": True, "write_configured": False}
        assert read_only.post("/api/import", json=run, headers=LOCAL).status_code == 503
