# Project status and remaining work

The local React chat runs end to end through FastAPI and LangChain. The shared authenticated deployment still needs gateway integration and live cloud verification.

| Component | Current state | Remaining work |
| --- | --- | --- |
| Dataset | All 92,374 normalized movie records and aligned vectors imported into Supabase | Maintain provenance and handle future catalog changes through the documented import process |
| Retrieval | Real BGE-M3 encoding, title lookup, binary HNSW retrieval, exact candidate reranking, and named actor/director lookup tested | Check relevance and latency over more requests and realistic concurrent use |
| LangChain stages | Initial intent parsing, follow-up preference updates, prior recommendation exclusion, reference-aware retrieval, and plot quote checks | Review preference satisfaction and explanation claims across more queries |
| FastAPI | One-shot and chat routes, typed responses, per-user conversation state, and shared engine lifecycle | Mount the verified gateway dependency and use shared session storage if deploying multiple workers |
| Gateway/authentication | `verified_user` extension point and denied-by-default behavior provided | Implement login/session or token verification, reject invalid requests, and forward trusted identity to the backend |
| Frontend | Conversation transcript, current preferences, follow-up input, different-movie batches, available posters, matched metadata, and evidence dialog | Connect gateway-managed login and validate the authenticated flow |
| Deployment | Local server startup verified; environment configuration template provided | Choose hosting, configure secrets and gateway/backend routes, configure allowed frontend origins where needed, and deploy |
| End-to-end delivery | Local chat configured with the Supabase catalog and a choice of DeepSeek or Ollama for generation | Test the shared gateway with the configured providers |

## Suggested team handoff

- **RAG owner:** Review generated explanations against source evidence across more queries and address remaining retrieval-quality issues.
- **Backend/gateway owner:** Implement verified authentication, wire it into the FastAPI application, configure the deployed services, and test upstream failure behavior.
- **Frontend owner:** Configure the gateway API prefix, login URL, and optional session path from [frontend setup](../frontend/README.md), then validate the real authenticated flow. The interface and HTTP client are implemented.
- **Team:** Run integrated requests covering the agreed user experience, inspect recommendation quality, and prepare a reproducible demonstration.

Use the [local chat instructions](../README.md#run-the-chat-locally) with the project's Supabase publishable key. The production application factory requires the gateway's verified authentication dependency.

## Frontend checks

The local Stephen Chow demo checks that a follow-up keeps the director, adds the year constraint, returns films with plot quotes, and excludes films from earlier replies. Browser checks cover loaded posters, evidence, source links, and the conversation transcript. Preview screenshots are local artifacts under ignored `output/playwright/`.
