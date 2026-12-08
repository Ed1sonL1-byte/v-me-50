"""Stable contracts shared with the gateway and the recommendation API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .genres import canonical_genre


class HardFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_year: int | None = Field(default=None, ge=1880, le=2100)
    max_year: int | None = Field(default=None, ge=1880, le=2100)
    max_runtime_minutes: int | None = Field(default=None, ge=1, le=1000)
    excluded_genres: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("excluded_genres")
    @classmethod
    def clean_genres(cls, genres: list[str]) -> list[str]:
        return list(dict.fromkeys(canonical_genre(genre) for genre in genres if genre.strip()))


class SoftPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prefer: list[str] = Field(default_factory=list, max_length=8)
    avoid: list[str] = Field(default_factory=list, max_length=8)


class PersonConstraint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=100)
    role: Literal["actor", "director", "either"] = "either"

    @field_validator("name")
    @classmethod
    def catalog_name(cls, name: str) -> str:
        if name.casefold() in {"stephen chow", "周星驰", "周星馳"}:
            return "Stephen Chow"
        return name


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reference_title: str | None = None
    reference_year: int | None = Field(default=None, ge=1880, le=2100)
    semantic_query: str = Field(min_length=3, max_length=600)
    hard_filters: HardFilters = Field(default_factory=HardFilters)
    soft_preferences: SoftPreferences = Field(default_factory=SoftPreferences)
    people: list[PersonConstraint] = Field(default_factory=list, max_length=4)
    exclude_reference_movie: bool = True


class ReferenceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    semantic_query: str = Field(min_length=3, max_length=600)


class Movie(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movie_id: str
    title: str
    year: int | None = None
    plot: str
    genres: list[str] = Field(default_factory=list)
    actors: list[str] = Field(default_factory=list)
    directors: list[str] = Field(default_factory=list)
    runtime_minutes: int | None = None
    source_url: str | None = None
    similarity: float | None = None


class RetrievalResult(BaseModel):
    reference: Movie | None = None
    candidates: list[Movie]


class SelectedMovie(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    movie_id: str
    explanation: str = Field(min_length=1, max_length=1000)
    evidence_quote: str = Field(min_length=1, max_length=1200)


class Selection(BaseModel):
    recommendations: list[SelectedMovie]


class MatchedMetadata(BaseModel):
    field: Literal["Director", "Cast", "Release year", "Runtime"]
    value: str


class Recommendation(BaseModel):
    movie_id: str
    title: str
    year: int | None
    genres: list[str]
    actors: list[str] = Field(default_factory=list)
    directors: list[str] = Field(default_factory=list)
    explanation: str
    evidence: str
    evidence_quote: str
    source_url: str | None
    poster_url: str | None = None
    matched_metadata: list[MatchedMetadata] = Field(default_factory=list)


class RecommendationResponse(BaseModel):
    recommendations: list[Recommendation]
    reference_movie_id: str | None = None
    message: str | None = None
    answer: str | None = None
