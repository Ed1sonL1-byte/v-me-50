"""Apply only the preference changes expressed in the current turn."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..models import HardFilters, Intent, PersonConstraint
from ..ports import StructuredChatModel
from .prompts import REFINEMENT_PROMPT
from .structured import invoke_structured


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    semantic_query: str | None = Field(default=None, min_length=3, max_length=600)
    people: list[PersonConstraint] | None = Field(default=None, max_length=4)
    hard_filters: HardFilters | None = None
    remove_filters: list[Literal["min_year", "max_year", "max_runtime_minutes", "excluded_genres"]] = Field(
        default_factory=list, max_length=4,
    )
    prefer: list[str] | None = Field(default=None, max_length=8)
    avoid: list[str] | None = Field(default=None, max_length=8)
    reference_title: str | None = Field(default=None, min_length=1, max_length=300)
    reference_year: int | None = Field(default=None, ge=1880, le=2100)
    clear_reference: bool = False
    exclude_reference_movie: bool | None = None


class IntentRefiner:
    def __init__(self, llm: StructuredChatModel):
        self.llm = llm

    def refine(self, previous: Intent, message: str) -> Intent:
        if message.casefold().rstrip("!.?。！？") in {
            "show different movies", "another batch", "more movies", "换一批", "再来一批",
        }:
            return previous
        chain = REFINEMENT_PROMPT | self.llm.with_structured_output(PreferenceUpdate)
        update = invoke_structured(chain, PreferenceUpdate, {
            "intent": previous.model_dump_json(), "message": message,
        })
        merged = previous.model_dump()
        for field in ("semantic_query", "people", "exclude_reference_movie"):
            value = getattr(update, field)
            if value is not None:
                merged[field] = value

        filters = merged["hard_filters"]
        for name in update.remove_filters:
            filters.pop(name, None)
        if update.hard_filters is not None:
            filters.update(update.hard_filters.model_dump(exclude_unset=True, exclude_none=True))
        for preference in ("prefer", "avoid"):
            values = getattr(update, preference)
            if values is not None:
                merged["soft_preferences"][preference] = values

        if update.clear_reference:
            merged["reference_title"] = merged["reference_year"] = None
        if update.reference_title is not None:
            if update.reference_title.casefold() != (merged["reference_title"] or "").casefold():
                merged["reference_year"] = None
            merged["reference_title"] = update.reference_title
        if merged["reference_title"] is not None and update.reference_year is not None:
            merged["reference_year"] = update.reference_year
        return Intent.model_validate(merged)
