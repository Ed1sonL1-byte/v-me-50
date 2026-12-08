from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from v_me_50.api import recommendation_router
from v_me_50.models import RecommendationResponse
from v_me_50.errors import ConfigurationError, InvalidModelOutput, ModelUnavailable, RepositoryUnavailable


class StubEngine:
    def recommend(self, request: str) -> RecommendationResponse:
        assert request == "Family drama"
        return RecommendationResponse(recommendations=[], message="No candidates")


def test_optional_qwen_flag_reaches_one_shot_engine():
    class Engine:
        def recommend(self, query, *, use_qwen_reranking=False):
            assert query == 'Family drama'
            assert use_qwen_reranking is True
            return RecommendationResponse(recommendations=[])

    from v_me_50.api.application import create_app
    with TestClient(create_app(engine=Engine(), verified_user=lambda: 'user')) as client:
        response = client.post('/v1/recommendations', json={'query': 'Family drama', 'use_qwen_reranking': True})
    assert response.status_code == 200


def test_chat_opt_in_and_cached_retry_keep_the_selected_mode():
    from uuid import uuid4
    from v_me_50.api.application import create_app
    from v_me_50.models import Intent
    from v_me_50.rag.pipeline import RecommendationTurn

    calls = []

    class Engine:
        def recommend_turn(self, message, **kwargs):
            calls.append(kwargs)
            return RecommendationTurn(Intent(semantic_query='Family drama'), RecommendationResponse(recommendations=[]))

    body = {'turn_id': str(uuid4()), 'message': 'Family drama', 'use_qwen_reranking': True}
    with TestClient(create_app(engine=Engine(), verified_user=lambda: 'user')) as client:
        first = client.post('/v1/chat', json=body)
        assert first.status_code == 200
        assert client.post('/v1/chat', json=body).json() == first.json()
        changed = {**body, 'use_qwen_reranking': False}
        assert client.post('/v1/chat', json=changed).status_code == 409
        following = client.post('/v1/chat', json={
            'turn_id': str(uuid4()), 'session_id': first.json()['session_id'], 'action': 'next_batch',
        })
        assert following.status_code == 200
    assert [call['use_qwen_reranking'] for call in calls] == [True, False]


def test_route_uses_verified_principal_dependency():
    app = FastAPI()

    def verified_user():
        return "user-123"

    app.include_router(recommendation_router(StubEngine(), verified_user))
    response = TestClient(app).post("/v1/recommendations", json={"query": "Family drama"})
    assert response.status_code == 200
    assert response.json()["message"] == "No candidates"


def test_route_rejects_missing_principal():
    app = FastAPI()

    def verified_user():
        raise HTTPException(status_code=401, detail="Authentication required")

    app.include_router(recommendation_router(StubEngine(), verified_user))
    response = TestClient(app).post("/v1/recommendations", json={"query": "Family drama"})
    assert response.status_code == 401


def test_application_starts_without_loading_models_and_fails_closed():
    from v_me_50.app import create_app
    calls = []
    def builder():
        calls.append("initialized")
        return StubEngine()
    with TestClient(create_app(engine_factory=builder)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert "/v1/recommendations" in client.get("/openapi.json").json()["paths"]
        assert client.post("/v1/recommendations", json={"query": "Family drama"}).status_code == 503
    assert calls == []


def test_application_reuses_and_closes_its_engine():
    from v_me_50.app import create_app
    calls = []
    class Engine(StubEngine):
        def close(self):
            calls.append("closed")
    def builder():
        calls.append("initialized")
        return Engine()
    with TestClient(create_app(verified_user=lambda: "verified-user", engine_factory=builder)) as client:
        for _ in range(2):
            assert client.post("/v1/recommendations", json={"query": "Family drama"}).status_code == 200
    assert calls == ["initialized", "closed"]


@pytest.mark.parametrize("error,status", [
    (ConfigurationError, 503), (RepositoryUnavailable, 503), (ModelUnavailable, 503), (InvalidModelOutput, 502),
])
def test_upstream_errors_have_safe_http_responses(error, status):
    class FailingEngine:
        def recommend(self, request):
            raise error("upstream-sensitive-debug-text")
    app = FastAPI()
    app.include_router(recommendation_router(FailingEngine(), lambda: "verified-user"))
    response = TestClient(app).post("/v1/recommendations", json={"query": "Family drama"})
    assert response.status_code == status
    assert "upstream-sensitive-debug-text" not in response.text
