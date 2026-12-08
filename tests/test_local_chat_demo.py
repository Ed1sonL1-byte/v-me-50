import sys

from fastapi.testclient import TestClient

from scripts import local_chat_demo
from v_me_50.models import RecommendationResponse


def test_local_demo_accepts_project_frontend_port_and_rejects_other_origins(monkeypatch):
    apps = []

    class Engine:
        def recommend(self, query):
            return RecommendationResponse(recommendations=[])

    monkeypatch.setattr(sys, 'argv', ['local_chat_demo.py'])
    monkeypatch.setattr(local_chat_demo, 'create_engine', lambda **_kwargs: Engine())
    monkeypatch.setattr(local_chat_demo.uvicorn, 'run', lambda app, **_kwargs: apps.append(app))
    local_chat_demo.main()
    with TestClient(apps[0], client=('127.0.0.1', 12345)) as client:
        body = {'query': 'Family drama'}
        for port in (5173, 5174):
            response = client.post('/v1/recommendations', json=body,
                                   headers={'Origin': f'http://127.0.0.1:{port}'})
            assert response.status_code == 200
        response = client.post('/v1/recommendations', json=body,
                               headers={'Origin': 'http://127.0.0.1:9999'})
        assert response.status_code == 403
