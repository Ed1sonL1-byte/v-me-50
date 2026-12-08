"""Compose the recommendation stages; no HTTP, environment, or SQL concerns."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..errors import ConfigurationError, InvalidRequest
from ..models import Intent, RecommendationResponse
from ..ports import CandidateReranker, MovieRepository, QueryEmbedder, StructuredChatModel
from .answer import ChatReplyWriter
from .intent import IntentParser
from .query import ReferenceQueryBuilder
from .refinement import IntentRefiner
from .retrieval import MovieRetriever
from .selection import RecommendationSelector


@dataclass(frozen=True)
class RecommendationTurn:
    intent: Intent
    response: RecommendationResponse


class RecommendationEngine:
    def __init__(self, *, llm: StructuredChatModel, embedder: QueryEmbedder, repository: MovieRepository,
                 candidate_limit: int = 20, closers: Sequence[Callable[[], None]] = (),
                 reply_writer: ChatReplyWriter | None = None,
                 reranker: CandidateReranker | None = None):
        self.intent_parser = IntentParser(llm)
        self.refiner = IntentRefiner(llm)
        self.query_builder = ReferenceQueryBuilder(llm)
        self.retriever = MovieRetriever(embedder=embedder, repository=repository, candidate_limit=candidate_limit)
        self.selector = RecommendationSelector(llm)
        self.reply_writer = reply_writer
        self.reranker = reranker
        self._closers = tuple(closers)
        self._closed = False

    def recommend(self, request: str, *, use_qwen_reranking: bool = False) -> RecommendationResponse:
        return self._recommend_turn(request, use_qwen_reranking=use_qwen_reranking).response

    def recommend_turn(self, message: str | None, *, previous: Intent | None = None,
                       shown_movie_ids: frozenset[str] = frozenset(),
                       max_results: int = 5, use_qwen_reranking: bool = False) -> RecommendationTurn:
        turn = self._recommend_turn(
            message, previous=previous, shown_movie_ids=shown_movie_ids, max_results=max_results,
            use_qwen_reranking=use_qwen_reranking,
        )
        if self.reply_writer and turn.response.recommendations:
            turn.response.answer = self.reply_writer.write(message, turn.intent, turn.response.recommendations)
        return turn

    def _recommend_turn(self, message: str | None, *, previous: Intent | None = None,
                        shown_movie_ids: frozenset[str] = frozenset(), max_results: int = 5,
                        use_qwen_reranking: bool = False) -> RecommendationTurn:
        if self._closed:
            raise ConfigurationError("The recommendation engine has shut down.")
        request = message.strip() if message is not None else ""
        if message is not None and not 3 <= len(request) <= 1000:
            raise InvalidRequest("Request must contain 3 to 1000 characters.")
        if previous is None:
            if message is None:
                raise InvalidRequest("Start a movie conversation before requesting another batch.")
            intent = self.intent_parser.parse(request)
        elif message is None:
            intent = previous
        else:
            intent = self.refiner.refine(previous, request)

        # The structured intent captures all active preferences, including those
        # inherited from earlier turns. The latest message alone cannot do that.
        search_request = request if previous is None else intent.semantic_query
        reference = self.retriever.resolve_reference(intent)
        query = self.query_builder.build(search_request, intent, reference)
        retrieved = self.retriever.search(
            intent, reference=reference, semantic_query=query, exclude_movie_ids=shown_movie_ids,
        )
        reference_id = reference.movie_id if reference else None
        if not retrieved.candidates:
            return RecommendationTurn(intent, RecommendationResponse(
                recommendations=[], reference_movie_id=reference_id,
                message=("I couldn’t find another movie with these preferences. Try broadening your request."
                         if shown_movie_ids else "No movies satisfy the available evidence and hard filters."),
            ))
        candidates = retrieved.candidates
        if use_qwen_reranking:
            if self.reranker is None:
                raise ConfigurationError("Qwen reranking is not configured.")
            candidates = self.reranker.rerank(query, candidates)
        recommendations = self.selector.select(
            search_request, intent, reference, candidates, max_results=max_results,
        )
        return RecommendationTurn(intent, RecommendationResponse(
            recommendations=recommendations, reference_movie_id=reference_id,
            message=None if recommendations else "No evidence-supported recommendations could be produced.",
        ))

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            for close in self._closers:
                close()
