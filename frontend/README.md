# V Me 50 frontend

React, TypeScript, and Vite movie chat. Each message can refine the current preferences or request a fresh batch. Cards show available film posters and matched catalog details, with an evidence dialog for the plot excerpt, full plot, and source.

## Run locally

Use Node.js 24 LTS:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. `npm run build` checks TypeScript and creates `dist/`. `npm test` checks API contracts and recommendation interactions. `npm run preview` serves the static build. The development proxy is not part of production builds or the preview server.

Run these commands from the repository root before entering `frontend/`. On later starts, dependencies are already installed, so only `cd frontend` and `npm run dev` are needed. Configuration is optional for the default local target; to customize it, copy `.env.example` to `.env` inside `frontend/` only if `.env` does not already exist, edit the values, and restart Vite. Keep model credentials out of this frontend file.

Start the [local chat API](../README.md#run-the-chat-locally) in another terminal for live requests. The sample preview works without the API. Use `Ctrl+C` to stop the frontend.

## Gateway integration

- `VITE_GATEWAY_BASE_URL` defaults to `/api`. The client calls `POST /api/v1/chat` with gateway-managed cookies. It sends the message, action, turn UUID, and session UUID after the first turn. See the [chat API contract](../docs/backend-integration.md#multi-turn-chat).
- `GATEWAY_PROXY_TARGET` configures only the development proxy; `/api` is removed when forwarding. The default local FastAPI target intentionally returns 503 until its gateway verification dependency is implemented.
- `VITE_GATEWAY_LOGIN_URL` points to the gateway's sign-in page. That page owns login, session creation, and the return redirect. With no configured page, the sign-in button explains that login is unavailable.
- `VITE_GATEWAY_SESSION_PATH` is optional and relative to the gateway base URL. Set it only after implementing a session endpoint. The proposed response is `{ "user": { "id": "...", "name": "..." } }`, or `{ "user": null }` / 401 for a signed-out user. No session request is made with a blank setting. This is a proposed gateway contract, not an endpoint implemented by the RAG backend.

Production must serve the built files and route `/api` through the real gateway. A same-origin gateway with an HttpOnly session cookie is the intended setup. A separate API origin requires explicit allowed origins and credentialed CORS at the gateway. Authentication and identity verification remain server responsibilities. All `VITE_*` values are public build-time configuration; secrets belong on the backend.

Ambiguous-title choices append the chosen title and year to the failed message. The chat allows retrying the latest request and keeps earlier successful replies visible. **New chat** opens a fresh conversation. Reloading the page clears the displayed conversation.

The **Use Qwen reranking** checkbox is off by default and appears on both the initial
search and follow-up composer. Its note explains that reranking may take longer,
especially on first use. Each request carries `use_qwen_reranking`; retries preserve
the failed request's mode, and **New chat** resets the option. The client waits up to
ten minutes for opted-in requests and two minutes otherwise. The deployed gateway's
upstream timeout must also accommodate reranking.

## Sample preview and attribution

“See a sample” shows the three catalog movies from the [September 27 retrieval inspection](../docs/retrieval-check.md) with manually written explanations. Live cards use a portrait image associated with the movie's Wikipedia article when available. Missing images use a placeholder.

Dataset: [Movie Plot Embeddings Dataset by NiklasAbraham](https://huggingface.co/datasets/NiklasAbraham/MoviePlotEmbeddingsDataset), revision `3300dbea0b3c5891c48eb7c468116c1062ccb8a9`. See [data import](../docs/data-import.md) for dataset and source licensing; each sample links its original source. This remains an academic, noncommercial demonstration.

## Module ownership

```text
src/
├── app/                          # Page composition
├── api/
│   ├── contracts.ts              # Runtime schemas and TypeScript contracts
│   └── gateway.ts                # Transport, cookies, timeouts, safe error messages
├── features/
│   ├── auth/AccountButton.tsx     # Gateway login redirect and optional session display
│   └── recommendations/
│       ├── useMovieChat.ts       # Session and request lifecycle
│       ├── MovieChat.tsx          # Transcript, updates, and current preferences
│       ├── QueryForm.tsx         # Input validation and example prompts
│       ├── Results.tsx           # Sample preview
│       ├── RecommendationCard.tsx
│       ├── EvidenceDialog.tsx
│       └── sample.ts             # Explicit demonstration data
├── styles.css                    # Responsive layout and reduced-motion support
└── test/setup.ts                 # Test environment
```

The backend RAG modules own intent parsing, embeddings, retrieval, and selection. The frontend consumes the public HTTP contract and renders the recommendations and their evidence.
