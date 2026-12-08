"""Conversation state and the HTTP contract for follow-up recommendations."""

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..models import Intent, RecommendationResponse
from ..rag.pipeline import RecommendationTurn


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: UUID | None = None
    turn_id: UUID
    message: str | None = Field(default=None, min_length=3, max_length=1000)
    action: Literal["refine", "next_batch"] = "refine"
    use_qwen_reranking: bool = False

    @model_validator(mode="after")
    def check_action(self) -> "ChatRequest":
        if self.action == "refine" and not self.message:
            raise ValueError("Enter a movie request or a change to your preferences.")
        if self.action == "next_batch" and (self.session_id is None or self.message is not None):
            raise ValueError("Another batch requires an existing conversation.")
        return self


class ChatResponse(RecommendationResponse):
    session_id: UUID
    intent: Intent


class TurnEngine(Protocol):
    def recommend_turn(self, message: str | None, *, previous: Intent | None = None,
                       shown_movie_ids: frozenset[str] = frozenset(),
                       max_results: int = 5, use_qwen_reranking: bool = False) -> RecommendationTurn: ...


@dataclass
class Conversation:
    session_id: UUID = field(default_factory=uuid4)
    lock: Lock = field(default_factory=Lock)
    intent: Intent | None = None
    shown_movie_ids: set[str] = field(default_factory=set)
    first_turn_id: UUID | None = None
    completed_turn_ids: set[UUID] = field(default_factory=set)
    last_request: ChatRequest | None = None
    last_response: ChatResponse | None = None
    touched_at: float = field(default_factory=monotonic)


class ConversationService:
    """Bounded, process-local state keyed by the verified gateway principal."""

    def __init__(self, engine: TurnEngine, enrich: Callable[[RecommendationResponse], None]):
        self.engine = engine
        self.enrich = enrich
        self._sessions: dict[tuple[str, UUID], Conversation] = {}
        self._lock = Lock()

    def respond(self, user_id: str, body: ChatRequest) -> ChatResponse:
        now = monotonic()
        with self._lock:
            self._sessions = {
                key: session for key, session in self._sessions.items()
                if now - session.touched_at < 3600 or session.lock.locked()
            }
            if body.session_id is None:
                session = next((item for (owner, _), item in self._sessions.items()
                                if owner == user_id and item.first_turn_id == body.turn_id), None)
                if session is None:
                    if len(self._sessions) >= 256:
                        raise HTTPException(status_code=429, detail="Too many active conversations. Try again later.")
                    session = Conversation(first_turn_id=body.turn_id)
                    self._sessions[(user_id, session.session_id)] = session
            else:
                session = self._sessions.get((user_id, body.session_id))
                if session is None or session.intent is None:
                    raise HTTPException(status_code=404, detail="This conversation has expired. Start a new chat.")
            if not session.lock.acquire(blocking=False):
                raise HTTPException(status_code=409, detail="This conversation is still processing a turn. Try again shortly.")

        try:
            if session.last_request and session.last_request.turn_id == body.turn_id:
                if session.last_request != body or session.last_response is None:
                    raise HTTPException(status_code=409, detail="This message ID was already used.")
                return session.last_response
            if body.turn_id in session.completed_turn_ids:
                raise HTTPException(status_code=409, detail="This message was already processed in an earlier turn.")
            if body.session_id is None and session.intent is not None:
                raise HTTPException(status_code=409, detail="Start a new chat to send a new search.")
            remaining_movies = 75 - len(session.shown_movie_ids)
            if remaining_movies <= 0 or len(session.completed_turn_ids) >= 75:
                raise HTTPException(status_code=410, detail="Start a new chat to keep exploring movies.")

            turn = self.engine.recommend_turn(
                body.message, previous=session.intent,
                shown_movie_ids=frozenset(session.shown_movie_ids), max_results=min(3, remaining_movies),
                use_qwen_reranking=body.use_qwen_reranking,
            )
            self.enrich(turn.response)
            response = ChatResponse(session_id=session.session_id, intent=turn.intent, **turn.response.model_dump())
            session.intent = turn.intent
            session.shown_movie_ids.update(movie.movie_id for movie in response.recommendations)
            session.completed_turn_ids.add(body.turn_id)
            session.last_request, session.last_response = body, response
            return response
        except Exception:
            if session.intent is None:
                with self._lock:
                    self._sessions.pop((user_id, session.session_id), None)
            raise
        finally:
            session.touched_at = monotonic()
            session.lock.release()
