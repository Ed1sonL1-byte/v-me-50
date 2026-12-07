"""Write a short reply using the recommendations that passed evidence checks."""

import json
import logging
import re

from pydantic import BaseModel, ConfigDict, Field

from ..errors import InvalidModelOutput, ModelUnavailable
from ..models import Intent, Recommendation
from ..ports import StructuredChatModel
from .prompts import CHAT_REPLY_PROMPT
from .structured import invoke_structured


logger = logging.getLogger(__name__)


def is_chinese_request(message: str) -> bool:
    han_characters = len(re.findall(r"[\u3400-\u9fff]", message))
    return (han_characters >= 5 or (han_characters >= 2 and len(message) < 30)) and not re.search(
        r"[ぁ-ゖァ-ヺ]", message,
    )


class PickReason(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    movie_id: str
    explanation: str = Field(min_length=1, max_length=400)


class ChatReply(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    answer: str = Field(min_length=1, max_length=480)
    reasons: list[PickReason] = Field(
        default_factory=list, description="One reason for every supplied movie, keyed by its movie ID.",
    )


class ChatReplyWriter:
    def __init__(self, llm: StructuredChatModel):
        self.chain = CHAT_REPLY_PROMPT | llm.with_structured_output(ChatReply)

    def write(self, message: str | None, intent: Intent, movies: list[Recommendation]) -> str:
        request = message or intent.semantic_query
        chinese = is_chinese_request(request)
        title = movies[0].title
        fallback = f"我会先推荐《{title}》。" if chinese else f"I’d start with {title}."
        facts = [
            movie.model_dump(include={
                "movie_id", "title", "year", "genres", "explanation", "evidence_quote", "matched_metadata",
            })
            for movie in movies
        ]
        try:
            reply = invoke_structured(self.chain, ChatReply, {
                "request": request,
                "language": "Chinese (简体中文)" if chinese else "the language of the latest request",
                "intent": intent.model_dump_json(),
                "another_batch": message is None,
                "movies": json.dumps(facts, ensure_ascii=False),
            })
        except (InvalidModelOutput, ModelUnavailable) as exc:
            logger.warning("Could not generate a conversational reply (%s).", type(exc).__name__)
            return fallback
        reasons = {reason.movie_id: reason.explanation for reason in reply.reasons}
        for movie in movies:
            if reason := reasons.get(movie.movie_id):
                movie.explanation = reason
        if title.casefold() in reply.answer.casefold() and not any(
            re.search(rf"\b{re.escape(movie.movie_id)}\b", reply.answer) for movie in movies
        ):
            return reply.answer
        return fallback
