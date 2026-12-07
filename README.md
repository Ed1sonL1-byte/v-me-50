# V Me 50

An AI-powered movie matching and recommendation system for CSE 5914, using a Retrieval-Augmented Generation (RAG) pipeline.

## Team

- Zelin Li
- Zijun Lu
- Sihao Ren
- Zhuotong Meng

## Project overview

Traditional movie recommendation systems often rely on genres, ratings, or user history. Our project explores recommendations that understand specific natural-language preferences, such as:

> I want a movie similar to Interstellar but with less science fiction and more focus on family relationships.

Users will describe what they want to watch. The system will retrieve relevant movies using plots, genres, themes, actors, directors, and other available metadata, then use an LLM to generate ranked recommendations with explanations grounded in the retrieved evidence.

## Planned user experience

1. Enter a movie request in natural language.
2. Receive ranked movie recommendations.
3. Read an explanation of why each movie matches the request.
4. Inspect the movie information retrieved to support each recommendation.

## Proposed pipeline

```text
Offline: Dataset → Cleaning + aligned embeddings → Supabase halfvec catalog + binary HNSW index

Online:  User request → Structured intent → Reference movie lookup (if needed)
                     → Query embedding + filters → Semantic or named-person candidate retrieval
                     → Exact cosine reranking on candidate vectors
                     → Constraint checks + preference reranking
                     → Recommendations with supporting evidence
```

Recommendations should refer to retrieved movie records and avoid inventing plot details or metadata. When the dataset cannot support a requested constraint, the system should make that limitation clear.

## Technology choices

FastAPI is selected for the backend, LangChain for RAG orchestration, React and TypeScript for the frontend, and a gateway for user authentication.

| Component | Candidate / decision needed |
| --- | --- |
| Dataset | [Movie Plot Embeddings Dataset](https://huggingface.co/datasets/NiklasAbraham/MoviePlotEmbeddingsDataset), revision `3300dbea0b3c5891c48eb7c468116c1062ccb8a9` |
| Retrieval | Binary HNSW candidate search, exact cosine reranking, and metadata filters |
| Movie lookup | Supabase queries for reference titles and structured metadata |
| Dataset storage | Supabase Postgres for all 92,374 cleaned records and vectors; source files remain on Hugging Face |
| Vector search | Supabase pgvector `halfvec(1024)` with a compact binary HNSW index and BGE-M3 query embeddings |
| Language model | DeepSeek V4.1 Flash (`deepseek-flash`) through its OpenAI-compatible API, configured server-side |
| Frontend | React + TypeScript + Vite, with recommendations and source-evidence display |
| Gateway | User authentication between the frontend and backend; implementation to be selected |
| Backend | Python with FastAPI for the recommendation API and RAG orchestration |
| RAG orchestration | LangChain within FastAPI for intent parsing, query embedding, filtered retrieval, reranking, and LLM calls |

## Development roadmap

- [x] Confirm the dataset revision, license, and key metadata fields.
- [x] Define a normalized movie record and import all 92,374 records with aligned vectors.
- [x] Implement pgvector retrieval and verify live title and vector searches.
- [x] Implement modular LangChain intent, reference-query, semantic/person retrieval, and selection stages with evidence-quote checks.
- [x] Implement a runnable FastAPI application factory and recommendation API contract.
- [x] Configure DeepSeek V4.1 Flash locally and validate a direct RAG request through Supabase.
- [x] Build the responsive web interface and configurable gateway API client.
- [x] Connect multi-turn chat with persistent preferences within a session, new batches, posters, and match evidence.
- [ ] Implement gateway authentication and connect its login/session endpoints.
- [ ] Evaluate relevance, preference satisfaction, explanation faithfulness, and latency.
- [ ] Prepare a reproducible demonstration and final project report.

## Repository guide

- `src/v_me_50/rag/`: recommendation workflow and LangChain stages.
- `src/v_me_50/adapters/`: BGE-M3, Supabase, and model-provider implementations.
- `src/v_me_50/api/`: FastAPI routes, application lifecycle, and gateway integration.
- `scripts/`: offline import and retrieval inspection commands using source modules.
- `sql/`: catalog and retrieval migrations.
- `tests/`: source-module, adapter, and API tests.
- `frontend/`: React application with separate API, authentication, and recommendation modules.
- `docs/module-boundaries.md`: module responsibilities and dependencies.
- `docs/project-status.md`: implemented components and remaining team work.
- `docs/project-plan.md`: architecture, data plan, and milestones.
- `.env.example`: server-side configuration variable names.
- `.gitignore`: excludes secrets, local environments, generated data, and build artifacts.

## Current status

The React chat calls FastAPI and LangChain for live recommendations. Follow-ups update preferences from earlier turns, and retrieval excludes films already recommended in the conversation. Result cards show available poster art, matched catalog facts, plot excerpts, and source links. Local and deployed backends retrieve movies and stored vectors from the same Supabase catalog. The shared deployment still needs gateway authentication. See [frontend setup](frontend/README.md) and [backend integration](docs/backend-integration.md).

## Local setup

Use Python 3.11 or newer and Node.js 24 LTS. Start from the repository root. The frontend and backend run in separate terminals; the gateway is a separate integration that has not been implemented yet.

### First-time installation

Create the Python environment and install backend dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[server,test]'
```

Install frontend dependencies:

```sh
cd frontend
npm ci
```

For local configuration, copy the root `.env.example` to `.env` and `frontend/.env.example` to `frontend/.env` if those files do not already exist. Keep existing credentials and configuration. The frontend defaults work without a configuration file; health, API documentation, and the sample preview do not require model credentials.

### Run the chat locally

Fill in the project's Supabase URL, publishable key, and model settings in the root `.env`. Start the loopback API from the repository root.

```sh
source .venv/bin/activate
set -a
source .env
set +a
python scripts/local_chat_demo.py
```

The API listens on `127.0.0.1:8000` and uses a local identity for development. BGE-M3 encodes search queries on the backend. Movie records and vectors stay in Supabase. Continue with the [frontend](#terminal-2-frontend).

To use [Ollama](https://ollama.com/) for language generation, start `OLLAMA_CONTEXT_LENGTH=16384 ollama serve` in another terminal. With the same Supabase environment loaded, run the following.

```sh
ollama pull qwen3:4b-instruct-2507-q4_K_M
python scripts/local_chat_demo.py --ollama-port 11434
```

Ollama mode uses the same Supabase catalog.

### Backend for gateway integration

Run from the repository root:

```sh
source .venv/bin/activate
python -m uvicorn v_me_50.app:create_app --factory --app-dir src --reload --host 127.0.0.1 --port 8000
```

- Health: `http://127.0.0.1:8000/health`
- API documentation: `http://127.0.0.1:8000/docs`
- OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

Export the backend settings from `.env` before starting Uvicorn. The application factory requires the gateway's verified authentication dependency to serve recommendations. `/health` reports process liveness. See [backend integration](docs/backend-integration.md).

### Terminal 2: frontend

Open a second terminal at the repository root:

```sh
cd frontend
npm run dev
```

Open [V Me 50 locally](http://127.0.0.1:5173/). Enter a movie request and use the chat input to refine it, or click **Show different movies** for a fresh batch. **Read the evidence** opens matching catalog fields, a plot excerpt, and the source. **See a sample** works without a running backend. The development proxy forwards `/api` to `http://127.0.0.1:8000`; configure the shared gateway and optional login/session endpoints using `frontend/.env.example`. Vite loads `frontend/.env` automatically; restart the frontend after changing configuration.

Stop either service with `Ctrl+C` in its terminal. If port 5173 or 8000 is already in use, check for an existing development server and stop it before restarting.

### Checks and production build

From the repository root with the Python environment activated:

```sh
python -m pytest -q
```

From `frontend/`:

```sh
npm test
npm run build
```

The frontend build is written to `frontend/dist/`. Use `npm run dev` locally for the `/api` proxy. The shared deployment needs to route `/api` through its gateway.
