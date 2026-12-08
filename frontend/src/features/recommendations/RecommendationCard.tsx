import { ArrowUpRight, BookOpen, Film } from "lucide-react";
import { useState } from "react";
import type { Recommendation } from "../../api/contracts";
import { webUrl } from "../../api/contracts";

export function RecommendationCard({
  movie,
  onEvidence,
}: {
  movie: Recommendation;
  onEvidence: (movie: Recommendation) => void;
}) {
  const source = webUrl(movie.source_url);
  const poster = webUrl(movie.poster_url);
  const [failedPoster, setFailedPoster] = useState<string | null>(null);
  return (
    <article className="movie-card">
      <div className="movie-poster">
        {poster && poster !== failedPoster ? (
          <img
            src={poster}
            alt={`${movie.title} poster`}
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => setFailedPoster(poster)}
          />
        ) : (
          <div className="poster-fallback" aria-label="Poster unavailable">
            <Film size={25} aria-hidden="true" />
          </div>
        )}
      </div>
      <div className="movie-content">
        <h3>{movie.title}</h3>
        <div className="movie-meta">
          <span>{movie.year ?? "Year unavailable"}</span>
          {movie.genres.length > 0 && (
            <span>{movie.genres[0].replace(/ film$/i, "")}</span>
          )}
        </div>
        {!!movie.matched_metadata?.length && (
          <ul className="movie-match-facts">
            {movie.matched_metadata.map((fact) => (
              <li key={`${fact.field}:${fact.value}`}>
                {fact.field}: {fact.value}
              </li>
            ))}
          </ul>
        )}
        <p className="movie-explanation">
          <strong>Why it fits</strong>{" "}
          {movie.explanation}
        </p>
        <div className="movie-actions">
          <button onClick={() => onEvidence(movie)}>
            <BookOpen size={15} />
            Read the evidence
          </button>
          {source && (
            <a href={source} target="_blank" rel="noopener noreferrer">
              Source
              <ArrowUpRight size={14} />
              <span className="sr-only">
                {" "}
                for {movie.title} (opens a new tab)
              </span>
            </a>
          )}
        </div>
      </div>
    </article>
  );
}
