# Movie catalog update demo

This demo runs its own local page and FastAPI server. It uses `public.movies` and the existing `match_movies` RPC. No LLM, gateway, or Vite server is required.

## Run from the repository root

With the project's Python virtual environment active, install the existing server dependencies and the `.env` loader. Copy the example to `catalog_update/.env` and fill in the values for a Supabase test project that already has the movie schema and RPC.

```powershell
python -m pip install -e '.[server,test]' python-dotenv
Copy-Item catalog_update/.env.example catalog_update/.env
```

| Setting | Value |
| --- | --- |
| `CATALOG_UPDATE_SUPABASE_URL` | Base URL of the Supabase project to test |
| `CATALOG_UPDATE_SUPABASE_READ_KEY` | Publishable key or legacy `anon` key |
| `CATALOG_UPDATE_SUPABASE_WRITE_KEY` | Server-side secret key or legacy `service_role` key for that same project. Leave blank for discovery only. |
| `CATALOG_UPDATE_BGE_MODEL_PATH` | Local BGE-M3 model folder. Optional if the repo's original cache already has the model. |
| `CATALOG_UPDATE_ORIGINAL_CSV` | Optional pinned `final_dataset.csv` to check existing IMDb and TMDB IDs in addition to Wikidata IDs. |

If you need the model locally, download the BGE-M3 revision used in the original movie preview and point `CATALOG_UPDATE_BGE_MODEL_PATH` to the downloaded folder.

```powershell
hf download BAAI/bge-m3 --revision 5617a9f61b028005a4858fdac845db406aefb181 --local-dir Data/catalog-update-bge-m3
```

The test database needs the existing `sql/` schema, including public read and RPC access, plus `SELECT` and `INSERT` privileges on `public.movies` for `service_role`. A database owner can grant those privileges in the test database if needed. Use the write key only in the ignored server configuration file. Keep this demo bound to localhost.

```powershell
python -m uvicorn catalog_update.app:app --host 127.0.0.1 --port 8010 --env-file catalog_update/.env
```

Open `http://127.0.0.1:8010`.

## Demo with one movie

1. Click **Find one new movie**. The server checks up to 50 Wikidata candidates against their earliest recorded day-precision release and checks their Wikidata IDs against Supabase before fetching plots. It prepares the first eligible movie with a usable plot. If no suitable result is found, widen the date window.
2. Inspect the preview and click **Import 1 movie**. It uses the existing `halfvec(1024)` field and inserts by primary key. If the ID already exists, Supabase keeps its original record. Retrying after a timeout uses the same ID.
3. Click **Verify in plot search**. The demo checks that the movie is visible with the read key and uses the prepared plot embedding to test `match_movies` directly. A result shows the movie's rank in the top five. This checks whether the movie reaches vector retrieval using its own plot, without running a natural-language recommendation or calling an LLM.

Discovery keeps the latest prepared batch in server memory. Restarting the server or starting another discovery requires a new preview. Wikipedia attribution is visible in the demo. The database record stores the permanent article URL and the article revision in the existing source fields.

## Verify locally

```powershell
python -m pytest catalog_update/test_catalog_update.py -q
```

These tests use simulated Wikimedia, BGE-M3, and Supabase responses. A live write and retrieval run requires a configured test database and model.
