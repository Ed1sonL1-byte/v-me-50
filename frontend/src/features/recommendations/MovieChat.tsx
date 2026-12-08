import {
  ArrowUp,
  Clapperboard,
  LoaderCircle,
  Plus,
  RefreshCw,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { MovieIntent, Recommendation } from "../../api/contracts";
import { EvidenceDialog } from "./EvidenceDialog";
import { RerankingOption } from "./RerankingOption";
import { RecommendationCard } from "./RecommendationCard";
import type { ChatTurn, useMovieChat } from "./useMovieChat";
import "./movie-chat.css";

type MovieChatState = ReturnType<typeof useMovieChat>;

export function MovieChat({ chat }: { chat: MovieChatState }) {
  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<Recommendation | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const latestMessage = useRef<HTMLElement>(null);
  const latest = chat.turns.at(-1);
  const length = Array.from(draft.trim()).length;
  const locked = chat.pending || chat.awaitingRetry || chat.expired;

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    if (window.scrollY > 0) window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const container = thread.current;
    const turn = latestMessage.current;
    if (container && turn) {
      container.scrollTop +=
        turn.getBoundingClientRect().top -
        container.getBoundingClientRect().top -
        18;
    }
  }, [latest?.request.turn_id, latest?.status]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (locked || length < 3 || length > 1000) return;
    chat.send(draft.trim());
    setDraft("");
  }

  return (
    <section className="movie-chat" aria-labelledby="chat-title">
      <header className="chat-header">
        <h1 id="chat-title" ref={heading} tabIndex={-1}>
          Movie chat
        </h1>
        <button type="button" className="chat-new-button" onClick={chat.reset}>
          <Plus size={16} /> New chat
        </button>
      </header>
      <div className="chat-layout">
        <div className="chat-window">
          <div
            ref={thread}
            className="chat-thread"
            role="region"
            aria-label="Conversation"
            tabIndex={0}
          >
            {chat.turns.map((turn, index) => (
              <section
                className="chat-turn"
                key={turn.request.turn_id}
                ref={index === chat.turns.length - 1 ? latestMessage : null}
              >
                <div className="chat-user">
                  <span>You</span>
                  <p>{turn.message}</p>
                  {turn.request.use_qwen_reranking && (
                    <small>Qwen reranking enabled</small>
                  )}
                </div>
                <div className="chat-assistant">
                  <div className="chat-assistant-label">
                    <Clapperboard size={14} /> V Me 50
                  </div>
                  <TurnReply
                    turn={turn}
                    chat={chat}
                    latest={index === chat.turns.length - 1}
                    onEvidence={setSelected}
                  />
                </div>
              </section>
            ))}
          </div>
          <form className="chat-composer" onSubmit={submit}>
            <label className="sr-only" htmlFor="movie-query">
              Message the movie chat
            </label>
            <textarea
              id="movie-query"
              rows={2}
              value={draft}
              placeholder="Refine your search…"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === "Enter" &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              disabled={chat.expired}
              aria-invalid={length > 1000}
            />
            <RerankingOption
              checked={chat.useQwenReranking}
              onChange={chat.setUseQwenReranking}
              disabled={locked}
            />
            <div className="chat-composer-actions">
              <button
                className="chat-text-button"
                type="button"
                disabled={!chat.session || locked}
                onClick={chat.more}
              >
                <RefreshCw size={14} /> Show different movies
              </button>
              {length > 1000 && (
                <span className="chat-limit" role="alert">
                  1,000 characters max
                </span>
              )}
              <button
                className="chat-send-button"
                type="submit"
                disabled={locked || length < 3 || length > 1000}
              >
                Send <ArrowUp size={16} />
              </button>
            </div>
          </form>
        </div>
        <ActivePreferences intent={chat.session?.intent} />
      </div>
      {selected && (
        <EvidenceDialog movie={selected} onClose={() => setSelected(null)} />
      )}
    </section>
  );
}

function TurnReply({
  turn,
  chat,
  latest,
  onEvidence,
}: {
  turn: ChatTurn;
  chat: MovieChatState;
  latest: boolean;
  onEvidence: (movie: Recommendation) => void;
}) {
  if (turn.status === "pending") {
    return (
      <div className="chat-notice">
        <p role="status">
          <LoaderCircle className="spin" size={16} /> Finding matches and
          checking plot evidence…
        </p>
        <button className="chat-text-button" onClick={chat.cancel}>
          Cancel request
        </button>
      </div>
    );
  }
  if (turn.status === "cancelled") {
    return (
      <div className="chat-notice">
        <p>Request cancelled.</p>
        {latest && (
          <button className="chat-text-button" onClick={chat.retry}>
            Retry message
          </button>
        )}
      </div>
    );
  }
  if (turn.status === "error") {
    return (
      <div className="chat-notice">
        <p role="alert">{turn.error.message}</p>
        {latest && turn.error.candidates.length > 0 && (
          <div className="candidate-list">
            {turn.error.candidates.map((candidate) => (
              <button
                key={candidate.movie_id}
                onClick={() => chat.clarify(candidate)}
                disabled={candidate.year === null}
              >
                {candidate.title}{" "}
                <span>{candidate.year ?? "Year unavailable"}</span>
              </button>
            ))}
          </div>
        )}
        {latest && turn.error.candidates.length === 0 && !chat.expired && (
          <button className="chat-text-button" onClick={chat.retry}>
            Retry message
          </button>
        )}
      </div>
    );
  }
  if (turn.status !== "done") return null;
  const { recommendations, answer, message } = turn.response;
  const firstPick = recommendations[0];
  const reply =
    (firstPick && answer?.trim()) ||
    message ||
    (firstPick
      ? `I’d start with ${firstPick.title}. ${firstPick.explanation}`
      : "I couldn’t find a match. Try adjusting one of your preferences.");
  return (
    <>
      <div className="chat-answer" role={latest ? "status" : undefined}>
        {reply.split(/\n\s*\n/).map((paragraph, index) => (
          <p key={index}>{paragraph}</p>
        ))}
      </div>
      {recommendations.length > 0 && (
        <div className="chat-movie-grid">
          {recommendations.map((movie) => (
            <RecommendationCard
              key={movie.movie_id}
              movie={movie}
              onEvidence={onEvidence}
            />
          ))}
        </div>
      )}
    </>
  );
}

function ActivePreferences({ intent }: { intent: MovieIntent | undefined }) {
  const filters = intent?.hard_filters;
  const facts = intent
    ? [
        ...intent.people.map(({ name, role }) =>
          role === "either" ? name : `${name} · ${role}`,
        ),
        ...(intent.reference_title
          ? [
              `Like ${intent.reference_title}${intent.reference_year ? ` (${intent.reference_year})` : ""}`,
            ]
          : []),
        filters?.min_year != null ? `From ${filters.min_year}` : "",
        filters?.max_year != null ? `Through ${filters.max_year}` : "",
        filters?.max_runtime_minutes != null
          ? `Up to ${filters.max_runtime_minutes} min`
          : "",
        ...(filters?.excluded_genres.map((genre) => `No ${genre}`) ?? []),
      ].filter(Boolean)
    : [];
  return (
    <aside className="chat-preferences" aria-labelledby="current-preferences">
      <h2 id="current-preferences">Current preferences</h2>
      {intent ? (
        <>
          <p>{intent.semantic_query}</p>
          <PreferenceList label="Filters" values={facts} />
          <PreferenceList
            label="Prefer"
            values={intent.soft_preferences.prefer}
          />
          <PreferenceList
            label="Avoid"
            values={intent.soft_preferences.avoid}
          />
        </>
      ) : (
        <p>Preferences appear after your first reply.</p>
      )}
    </aside>
  );
}

function PreferenceList({
  label,
  values,
}: {
  label: string;
  values: string[];
}) {
  if (!values.length) return null;
  return (
    <div className="preference-list" data-preference={label.toLowerCase()}>
      <h3>{label}</h3>
      <ul>
        {[...new Set(values)].map((value) => (
          <li key={value}>{value}</li>
        ))}
      </ul>
    </div>
  );
}
