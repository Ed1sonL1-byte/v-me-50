"""Translate typed recommendation use cases and failures to HTTP."""

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..errors import (AmbiguousReference, ConfigurationError, InvalidModelOutput, InvalidRequest,
                      ModelUnavailable, RepositoryUnavailable, UnknownReference)
from ..models import RecommendationResponse
from ..ports import RecommendationService
from .chat import ChatRequest, ChatResponse, ConversationService


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=3, max_length=1000)
    use_qwen_reranking: bool = False


def recommendation_router(engine: RecommendationService, verified_user: Callable,
                          conversation: ConversationService | None = None) -> APIRouter:
    """The gateway supplies verified_user; client identity headers are not trusted."""
    router = APIRouter(prefix="/v1", tags=["recommendations"])

    @router.post("/recommendations", response_model=RecommendationResponse)
    def recommend(body: RecommendationRequest, user_id: str = Depends(verified_user)) -> RecommendationResponse:
        return handle_recommendation(user_id, lambda: (
            engine.recommend(body.query, use_qwen_reranking=True)
            if body.use_qwen_reranking else engine.recommend(body.query)
        ))

    if conversation is not None:
        @router.post("/chat", response_model=ChatResponse)
        def chat(body: ChatRequest, user_id: str = Depends(verified_user)) -> ChatResponse:
            return handle_recommendation(user_id, lambda: conversation.respond(user_id, body))

    return router


def handle_recommendation(user_id: str, run: Callable):
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        return run()
    except AmbiguousReference as exc:
        raise HTTPException(status_code=422, detail={
            "message": str(exc),
            "candidates": [{"movie_id": m.movie_id, "title": m.title, "year": m.year} for m in exc.matches],
        }) from exc
    except (UnknownReference, InvalidRequest) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Recommendation service is not configured") from exc
    except RepositoryUnavailable as exc:
        raise HTTPException(status_code=503, detail="Movie catalog is temporarily unavailable") from exc
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail="Recommendation model is temporarily unavailable") from exc
    except InvalidModelOutput as exc:
        raise HTTPException(status_code=502, detail="Recommendation model returned unusable data") from exc
