"""Application assembly, gateway extension point, and shared engine lifetime."""

from collections.abc import Callable
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException

from ..adapters.posters import WikipediaPosters
from ..errors import ConfigurationError
from ..models import Intent, RecommendationResponse
from ..ports import RecommendationService
from ..rag.pipeline import RecommendationTurn
from .chat import ConversationService
from .routes import recommendation_router


def default_engine_factory() -> RecommendationService:
    from ..factory import create_engine
    return create_engine()


def unconfigured_auth() -> str:
    raise HTTPException(status_code=503, detail="Gateway authentication is not configured")


class LazyRecommendationService:
    """Initialize once after authentication; model loading is never done per request."""

    def __init__(self, builder: Callable[[], RecommendationService]):
        self.builder = builder
        self._engine: RecommendationService | None = None
        self._lock = Lock()
        self._closed = False

    def recommend(self, request: str, *, use_qwen_reranking: bool = False) -> RecommendationResponse:
        if use_qwen_reranking:
            return self._get_engine().recommend(request, use_qwen_reranking=True)
        return self._get_engine().recommend(request)

    def recommend_turn(self, message: str | None, *, previous: Intent | None = None,
                       shown_movie_ids: frozenset[str] = frozenset(),
                       max_results: int = 5, use_qwen_reranking: bool = False) -> RecommendationTurn:
        recommend_turn = getattr(self._get_engine(), "recommend_turn", None)
        if recommend_turn is None:
            raise ConfigurationError("The recommendation engine does not support conversation turns.")
        return recommend_turn(message, previous=previous, shown_movie_ids=shown_movie_ids,
                              max_results=max_results, use_qwen_reranking=use_qwen_reranking)

    def _get_engine(self) -> RecommendationService:
        with self._lock:
            if self._closed:
                raise ConfigurationError("The recommendation service has shut down.")
            if self._engine is None:
                self._engine = self.builder()
            return self._engine

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._engine is not None:
                close = getattr(self._engine, "close", None)
                if close:
                    close()
                self._engine = None


def create_app(*, verified_user: Callable | None = None, engine: RecommendationService | None = None,
               engine_factory: Callable[[], RecommendationService] = default_engine_factory) -> FastAPI:
    service = LazyRecommendationService(engine_factory if engine is None else lambda: engine)
    posters = WikipediaPosters()
    conversation = ConversationService(service, posters.enrich)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            posters.close()
            if engine is None:
                service.close()

    app = FastAPI(title="V Me 50 Recommendation API", version="0.1.0", lifespan=lifespan)
    app.include_router(recommendation_router(service, verified_user or unconfigured_auth, conversation))

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
