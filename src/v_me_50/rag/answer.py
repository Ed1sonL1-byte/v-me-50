"""Explain the recommendations that passed evidence checks."""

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

SCENE_CONTENT = re.compile(
    r"\b(?:graphic|gory|gore|bloody|bloodshed|explicit|violen(?:ce|t)|nudity|sexual content)\b|血腥|露骨|暴力|裸露",
    re.IGNORECASE,
)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])")


def is_chinese_request(message: str) -> bool:
    han_characters = len(re.findall(r"[\u3400-\u9fff]", message))
    return (han_characters >= 5 or (han_characters >= 2 and len(message) < 30)) and not re.search(
        r"[ぁ-ゖァ-ヺ]", message,
    )


def plot_reason(text: str, *, check_content: bool) -> str:
    if not check_content:
        return text.strip()
    # Keep scene-level screening separate from recommendations based on plot summaries.
    return " ".join(sentence for sentence in SENTENCE_BREAK.split(text) if not SCENE_CONTENT.search(sentence)).strip()


class PickReason(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    movie_id: str
    hook: str = Field(
        min_length=1, max_length=420, description="One sentence with a concrete premise or catalog fact, without the title.",
    )
    fit: str = Field(
        min_length=1, max_length=420, description="Explain how the hook matches the user's preferences or where the fit is partial.",
    )


class ChatReply(BaseModel):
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
        opening = (
            (f"这一批可以先看《{title}》。" if message is None else f"我会先推荐《{title}》。")
            if chinese
            else (f"From this batch, I’d start with {title}. " if message is None else f"I’d start with {title}. ")
        )
        scene_preferences = [value for value in intent.soft_preferences.avoid if SCENE_CONTENT.search(value)]
        check_content = bool(scene_preferences)
        reply_intent = intent.model_dump()
        # The chat renders scene-content uncertainty separately from the story matches.
        reply_intent["soft_preferences"]["avoid"] = [
            value for value in intent.soft_preferences.avoid if value not in scene_preferences
        ]
        # Evidence quotes can come from the ending. Use opening plot text for the reply.
        facts = [
            {
                **movie.model_dump(include={
                    "movie_id", "title", "year", "genres", "matched_metadata",
                }),
                "plot_setup": movie.evidence[:600],
            }
            for movie in movies
        ]
        try:
            reply = invoke_structured(self.chain, ChatReply, {
                "request": intent.semantic_query if check_content else request,
                "language": "Chinese (简体中文)" if chinese else "the language of the latest request",
                "intent": json.dumps(reply_intent, ensure_ascii=False),
                "movies": json.dumps(facts, ensure_ascii=False),
            })
        except (InvalidModelOutput, ModelUnavailable) as exc:
            logger.warning("Could not generate a conversational reply (%s).", type(exc).__name__)
            reply = ChatReply()
        reasons = {reason.movie_id: reason for reason in reply.reasons}
        alternatives = []
        for index, movie in enumerate(movies):
            reason = reasons.get(movie.movie_id)
            hook = plot_reason(reason.hook, check_content=check_content) if reason else ""
            fit = plot_reason(reason.fit, check_content=check_content) if reason else ""
            movie.explanation = (
                " ".join(part for part in (hook, fit) if part)
                or plot_reason(movie.explanation, check_content=check_content)
                or SENTENCE_BREAK.split(movie.evidence, maxsplit=1)[0]
            )
            if index > 0:
                summary = SENTENCE_BREAK.split(hook or movie.explanation, maxsplit=1)[0]
                alternatives.append(f"{movie.title} — {summary}")

        paragraphs = [opening + movies[0].explanation]
        if alternatives:
            paragraphs.append("\n".join(alternatives))
        if scene_preferences:
            preferences = ", ".join(scene_preferences)
            paragraphs.append(
                f"剧情摘要无法核实是否有你想避开的场面（{preferences}）。"
                if chinese
                else f"The plot summaries can’t verify your content preference ({preferences})."
            )
        return "\n\n".join(paragraphs)
