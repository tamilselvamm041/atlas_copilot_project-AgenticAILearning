# atlas_copilot_project-AgenticAILearning

## Repository layout

- `backend/src/` contains the evolving Python Atlas application.
- `backend/playground/` contains standalone Python demos and class exercises.
- `backend/tests/` contains backend tests.
- `frontend/src/` contains the evolving React Atlas application.
- `frontend/playground/` contains standalone React and TypeScript exercises.
- `data/` contains sample data shared by both apps.
- `docs/` contains class PDFs and other learning documentation.

## Local AI chat

The chat frontend sends messages to a local FastAPI backend. Keep the provider
key in `backend/.env` as `ATLAS_LLM_API_KEY` or
`OPENAI_API_KEY`; optional settings are `ATLAS_LLM_MODEL` and
`ATLAS_LLM_BASE_URL`. The key is used only by the backend and must not be added
to frontend environment variables or source code.

The frontend has a separate `frontend/.env` for the public API origin only:
`VITE_API_BASE_URL=http://127.0.0.1:8000`. Never put provider credentials in
frontend environment variables. Copy the respective `.env.example` files to
`.env` when setting up a new checkout.

Start the backend from its project folder. It serves the chat endpoints and the
in-memory `GET /documents` endpoint:

```powershell
Set-Location backend
uv sync
uv run uvicorn atlas.chat_api:app --app-dir src --host 127.0.0.1 --port 8000 --reload
```

In another terminal, start the frontend:

```powershell
Set-Location frontend
npm run dev
```

Open the Vite URL printed in the frontend terminal. The frontend calls the
backend directly, and the backend allows CORS requests from
`http://localhost:5173` and `http://127.0.0.1:5173`. If Vite uses a different
port, add that frontend origin to the backend's `allow_origins` list.

## Run with Docker

From the repository root, build both images:

```powershell
docker build -f .\backend\Dockerfile -t atlas-backend .\backend
docker build --build-arg VITE_API_BASE_URL=http://localhost:8000 -f .\frontend\Dockerfile -t atlas-frontend .\frontend
```

Ensure `backend\.env` exists and contains `ATLAS_LLM_API_KEY` or
`OPENAI_API_KEY` before starting the backend. Then run these commands in
separate terminals from the repository root:

```powershell
docker run --rm --name atlas-backend -p 8000:8000 --env-file .\backend\.env atlas-backend
```

```powershell
docker run --rm --name atlas-frontend -p 5173:80 atlas-frontend
```

Open `http://localhost:5173`. The frontend image embeds
`VITE_API_BASE_URL` at build time; set the build argument to the API's
browser-accessible URL when it is not `http://localhost:8000`.

Run backend tests from the project folder:

```powershell
Set-Location backend
uv run pytest -q
```

Individual Python exercises live in `backend/playground/`. For example, from
`backend`, generate the shared sample log and analyze it:

```powershell
uv run python playground/generate_log_file.py
uv run python playground/log_traige.py ..\data\support.log
```

The Day 11 Try it 1 embedding comparison uses `text-embedding-3-small` and
requires `ATLAS_LLM_API_KEY` or `OPENAI_API_KEY` in `backend/.env`:

```powershell
Set-Location backend
uv run python playground/day11_try_it_1_embeddings.py
```

The Day 11 Lab 11 Mini-RAG loads `data/corpus.jsonl`, chunks the published
documents, and performs normalized cosine retrieval with metadata filters:

```powershell
Set-Location backend
uv run python -m atlas.rag.ingest
```

## Frontend routes and demo sign-in

The frontend provides `/`, `/documents`, `/documents/:docId`, `/login`,
`/chat`, and `/performance` routes. Unauthenticated visits to `/chat` redirect
to `/login` and return to the requested chat URL after signing in. The chat
route is lazy-loaded. The demo sign-in stores a token in memory and attaches it
as a bearer token to API requests, including streaming requests. Reloading the
page clears the token. This client-side guard and demo token are for learning
only; protected backend endpoints must enforce authentication independently.

## Frontend performance demo

Open `/performance` while running the frontend to see a virtualized 10,000-row
support-event list. Click **Measure render** to capture an update with React
Profiler; the page reports actual and base render durations and how many rows
are mounted. The Day 8 streaming panel and Day 9 performance page are in
`frontend/playground/` and are rendered by the Atlas app. From `frontend`, run
`npm run size` to make a production build and check the Brotli-compressed
JavaScript budgets: 120 KB for the entry bundle and 350 KB for all JavaScript
chunks combined.

## Streaming chat

The “Stream from the server” panel uses `POST /api/chat/stream` on the same
FastAPI backend as the regular chat panel. It sends recent conversation
history and receives `status`, `token`, `done`, and `error` server-sent events
from the configured AI provider. Stop cancels the request; if streaming fails,
already received text remains visible and the response can be retried.

The deterministic SSE exercise is in `backend/playground/stream_demo.py` and
does not require the chat API key. Start it separately from `backend`:

```powershell
Set-Location backend
uv run uvicorn stream_demo:app --app-dir playground --host 127.0.0.1 --port 8001 --reload
```

Its `POST /stream` endpoint echoes a fixed response template and supports the
`?fail=true` query parameter to demonstrate an SSE error after twenty tokens.

## Generate the typed API schema

Export the backend's OpenAPI document, then generate the frontend API schema
types:

```powershell
Set-Location backend
uv run python -m atlas.export_openapi
Set-Location ..\frontend
npm run generate:client
```

The generated types are written to `frontend/src/api/schema.d.ts` from
`frontend/openapi.json`. Regenerate them after changing the backend API.