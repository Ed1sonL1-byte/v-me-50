# Backend integration

The RAG workflow is in `src/v_me_50/rag`, service adapters are in `adapters`, and HTTP integration is in `api`. See [module boundaries](module-boundaries.md). The source exposes a FastAPI application factory and a router factory; the gateway authentication implementation belongs to the backend/gateway team. No identity value supplied directly in a client header is trusted by this module.

## Team handoff points

| Component | Provided interface | Remaining integration |
| --- | --- | --- |
| Frontend | React client sends messages to `POST /v1/chat` and renders intent, recommendations, and evidence | Configure the actual gateway API prefix, login URL, and optional session path |
| Gateway | `verified_user` dependency passed to `create_app(verified_user=...)` | Verify the gateway-issued identity/session and return a nonempty trusted user ID |
| FastAPI backend | `create_app(verified_user=...)`, `create_engine()`, and the router factory; `engine.recommend(query)` for internal use | Supply verified authentication, configure model credentials and hosting, and deploy |

The server owns the extracted intent and returns it for display in the chat. It uses nested `soft_preferences.prefer` and `soft_preferences.avoid`, as shown in `examples/family-intent.json`. Explicitly named actors/directors match the corresponding cast or crew in the catalog before ranking by plot-vector similarity. For example, `周星驰电影` resolves to `Stephen Chow` and can return movies whose actor or director metadata contains that name. `retrieve_candidates(intent, embedder=..., repository=...)` runs retrieval without requiring an LLM and is available for inspection. The gateway owns user login and token verification.

## API contract

Use the application factory to mount both routes and manage the shared engine. The `verified_user` dependency must validate the gateway's authenticated principal and return a nonempty user ID.

```python
from fastapi import HTTPException
from v_me_50.app import create_app

def verified_user():
    # The gateway/backend team replaces this with verification of the
    # gateway-issued identity or session. This placeholder must fail closed.
    raise HTTPException(status_code=503, detail="Gateway auth is not configured")

app = create_app(verified_user=verified_user)
```

The existing `recommendation_router(engine, verified_user)` interface remains available for a backend that already owns its FastAPI application. `create_app()` initializes its own engine once, after the first authenticated request, and closes its clients on shutdown. If you supply a prebuilt engine with `create_app(engine=engine, ...)`, its creator owns cleanup.

For a local application exposing health and OpenAPI, run `uvicorn v_me_50.app:create_app --factory`. Its default auth dependency returns 503; replace it in the team's application to enable authenticated recommendations. `/health` reports process liveness, not model or authentication readiness.

`POST /v1/recommendations` accepts:

```json
{"query": "Like Interstellar, but more focused on family relationships"}
```

Both recommendation and chat requests accept `use_qwen_reranking`, defaulting to `false`.
When enabled, BGE-M3 still retrieves the candidate shortlist (20 by default). Qwen encodes
the active semantic query and those candidate plots, compares normalized vectors in its
own embedding space, and reorders the candidates before LLM selection. The database
continues to store the existing BGE-M3 vectors. The selected recommendations still pass
the existing movie-ID and plot-quote checks.

The optional encoder is `Qwen/Qwen3-Embedding-0.6B`, pinned to revision
`97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`. Set `QWEN_RERANK_MODEL` to use a local
copy of that model. It loads on the first opted-in request and is reused. A bounded
in-memory cache holds 256 plot vectors, keyed by movie ID and plot hash. Model calls
are serialized within each process. A reranking failure returns the existing safe 503
response, allowing the user to retry or send another request with the option disabled.
Set `HF_HOME` to the intended model-cache drive before starting the backend.

For example, a chat request can include:

```json
{"turn_id": "6ee6273d-dc97-44e6-891c-883fe904de35", "message": "Family reunion movies", "use_qwen_reranking": true}
```

The flag is selected per turn and also applies to `next_batch`. Retries preserve the
original turn ID and mode. Qwen can reorder only the retrieved shortlist. Its effect
on final recommendations and response time needs evaluation on the deployed hardware.

It returns `recommendations[]` with `movie_id`, `title`, `year`, `genres`, `explanation`, `evidence` (the source plot), `evidence_quote` (an excerpt verified to occur in that plot), and `source_url`, plus `reference_movie_id` when relevant. Results may be empty when no movie satisfies the hard constraints or no model selection passes evidence validation. Backend and gateway teams can add request IDs, rate limiting, and telemetry without changing the RAG logic.

| HTTP status | Meaning |
| --- | --- |
| 401 | No verified principal |
| 422 | Invalid request or unknown/ambiguous reference movie; ambiguity includes `detail.candidates` |
| 502 | Unusable structured output from the model |
| 503 | Authentication/configuration is missing, or the model/catalog is temporarily unavailable |

If a title is ambiguous, the frontend can ask the user to include its release year in the request. The internal intent schema now has `reference_year`, and reference resolution checks it against the returned title matches.

### Multi-turn chat

`POST /v1/chat` starts a session with a new client-generated UUID for `turn_id`.

```json
{
  "turn_id": "4de8f2e7-c54b-4ea2-8dd0-34f681054fdd",
  "action": "refine",
  "message": "Recommend some Stephen Chow-directed comedies."
}
```

The response includes `session_id`, the active `intent`, and up to three recommendations. When available, `answer` contains a short conversational reply. Each recommendation includes an `explanation` tied to the user's preferences, verified `evidence_quote`, and any available `matched_metadata` and `poster_url`. For follow-ups, send the returned `session_id` and a fresh `turn_id` with `action: "refine"` and a `message`. For another batch, use `action: "next_batch"` with the two IDs and omit `message`. The server keeps preferences and filters out previously returned movie IDs. Resend the same turn ID and body to retry the latest request safely.

Sessions are scoped to the verified user and kept in the API process for up to one hour of inactivity, with limits of 256 active sessions and 75 turns or shown films per session. A restart clears sessions. Use one worker for the demo and a shared session store before scaling to multiple workers. The chat can return 404 for an unavailable session, 409 for a conflicting turn, 410 when the conversation reaches its limit, and 429 when the session pool is full.

## Setup

Use Python 3.11 or newer and install the project with `pip install -e '.[server,data,test]'`. Export the variables shown in `.env.example` in the server environment; keep the LLM key server-side. The package does not automatically load a `.env` file. The local `.env` is ignored by Git and contains the DeepSeek key and the Supabase publishable key. The Supabase publishable key is used only for catalog reads and is sent in the `apikey` header, not as a Bearer JWT. The model adapter uses `ChatOpenAI` against DeepSeek's OpenAI-compatible API, with `OPENAI_MODEL=deepseek-flash` for V4.1 Flash. DeepSeek requires `LLM_STRUCTURED_OUTPUT_METHOD=function_calling` and `LLM_THINKING_MODE=disabled` for the forced tool calls used by LangChain's Pydantic output. Timeouts, retries, and candidate count are configurable in the template and validated by `settings.py`.

The query encoder loads `BAAI/bge-m3` locally on first use. The 1024-dimensional vectors already in Supabase are derived from this model. Any replacement encoder requires reindexing the movie vectors. The FastAPI route is synchronous because local encoding and database calls are synchronous; the backend should configure worker capacity accordingly.

## Data boundary

The catalog table and search functions are read-only for `anon` and `authenticated`. The movie data is public source material; user history and private preferences must be stored separately with owner-specific access control if added later. The authentication gateway remains responsible for protected API access.

The catalog contains all 92,374 films from the pinned [dataset revision](https://huggingface.co/datasets/NiklasAbraham/MoviePlotEmbeddingsDataset/tree/3300dbea0b3c5891c48eb7c468116c1062ccb8a9). Vectors use pgvector `halfvec(1024)` to remain within the [Free Plan's 500 MB database limit](https://supabase.com/docs/guides/platform/database-size). Local and deployed chat instances read the cleaned plots, metadata, and vectors from Supabase. The full source files are published on Hugging Face and are downloaded for imports. The [source dataset](https://huggingface.co/datasets/NiklasAbraham/MoviePlotEmbeddingsDataset) is licensed CC BY-NC 4.0 and requires attribution to the dataset and its underlying sources. Full-table exact vector search exceeded Supabase's statement timeout. This version uses a compact binary HNSW index to shortlist candidates and exact cosine distance to rerank them. Named-person lookups use a GIN index on actor/director arrays, then rank matching records by their stored plot embeddings. Database use is about 462 MB including indexes.

The RAG core has 31 existing passing offline tests, including an HTTP-to-pipeline test with a fake structured-output model and repository. Local direct requests through the real DeepSeek V4.1 Flash API and Supabase catalog returned five recommendations for both the Interstellar family-relationship example and `周星驰电影`; all returned quotes were found in the selected plots. This establishes a working direct RAG path; it does not establish that every explanation claim is correct or that the frontend/gateway/authentication flow is integrated. Evidence validation checks quote existence, not explanation entailment.

For a real retrieval-only example and its limitations, see [the family-theme query check](retrieval-check.md). `sql/004_fetch_ranked_records.sql` keeps full plot retrieval after candidate ranking to reduce work during vector search.
