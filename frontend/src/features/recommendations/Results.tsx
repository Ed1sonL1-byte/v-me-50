import { ArrowRight, Film, Sparkles } from "lucide-react";
import { useState } from "react";
import type { Recommendation } from "../../api/contracts";
import { EvidenceDialog } from "./EvidenceDialog";
import { RecommendationCard } from "./RecommendationCard";
import { sampleQuery, sampleResponse } from "./sample";

export function SampleResults({
  visible,
  onPreview,
}: {
  visible: boolean;
  onPreview: () => void;
}) {
  const [selected, setSelected] = useState<Recommendation | null>(null);
  if (!visible) {
    return (
      <section className="empty-intro" aria-label="Explore a sample">
        <div className="intro-icon">
          <Film size={23} />
        </div>
        <h2>Your taste goes beyond a genre.</h2>
        <p>Tell us the details. We’ll find the stories.</p>
        <button className="text-button" onClick={onPreview}>
          Explore a sample shortlist <ArrowRight size={15} />
        </button>
      </section>
    );
  }

  return (
    <section className="results" aria-labelledby="results-heading">
      <div className="sample-banner" role="status">
        <Sparkles size={16} />
        <p>
          <strong>Sample preview.</strong> Real catalog records with example
          explanations written by the team.
        </p>
      </div>
      <div className="results-heading">
        <div>
          <h2 id="results-heading">Your next opening scene.</h2>
          <p className="submitted-query">“{sampleQuery}”</p>
        </div>
        <span className="result-count">
          {sampleResponse.recommendations.length} movies
        </span>
      </div>
      <div className="results-grid">
        {sampleResponse.recommendations.map((movie) => (
          <RecommendationCard
            key={movie.movie_id}
            movie={movie}
            onEvidence={setSelected}
          />
        ))}
      </div>
      {selected && (
        <EvidenceDialog movie={selected} onClose={() => setSelected(null)} />
      )}
    </section>
  );
}
