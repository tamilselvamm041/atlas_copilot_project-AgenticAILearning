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

Open the **Tickets** page in the frontend to run the LangGraph ticket-answer
review end to end. Submit a ticket question, review the draft, and approve,
reject, or provide verified details for an unknown ticket. The active thread ID
is saved in the browser so a pending approval can be restored after refresh;
graph checkpoints are stored in `backend/.cache/ticket_approval_checkpoints.sqlite`.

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

The combined Day 12/13 Chroma retriever uses ChromaDB directly with OpenAI
`text-embedding-3-small`. It also sends traces to the `atlas-copilot` LangSmith
agent's `local` environment. Configure `ATLAS_LLM_API_KEY` or
`OPENAI_API_KEY`, and add `LANGSMITH_API_KEY` to `backend/.env`; the LangSmith
endpoint, agent ID, environment, and tracing flag are already set there. The
`atlas-copilot` agent must exist in the LangSmith workspace:

```powershell
Set-Location backend
uv run python playground/day12_day13_chroma_openai_retriever.py
```

Day 12 Lab 12 evaluates the same 40 labeled cases against dense, hybrid,
reranked, rewritten, and HyDE retrieval. It prints a measured table in the
page-39 format and writes detailed results to `backend/eval/report.json` and
`backend/eval/REPORT.md`. The answer model uses `ATLAS_LLM_API_KEY` or
`OPENAI_API_KEY`; set `ATLAS_JUDGE_MODEL` to a different model family for
faithfulness and relevance judging (defaults to `gpt-4.1-mini`). Optional judge credentials are
`ATLAS_JUDGE_API_KEY` and `ATLAS_JUDGE_BASE_URL`. Add these settings to
`backend/.env` before running the full evaluation.

```powershell
Set-Location backend
uv run python -m atlas.eval.run_eval
```

For a quick smoke run, use `uv run python -m atlas.eval.run_eval --limit 2`;
smoke-run scores are not final eval results.

Day 13 Try its 1-3 are a standalone playground demo of runnable methods,
parallel and routed LCEL chains, structured intent output, answer streaming,
and a `get_ticket` tool round trip. It runs with fake models by default and
does not make API calls:

```powershell
Set-Location backend
uv run python playground/day13_try_it_1_to_3.py
```

Pass `--live` to run the chat examples using the configured model in
`backend/.env`; this makes model API calls.

Day 14's hand-built agent uses the OpenAI SDK directly and implements the
tool-call loop, tool dispatch, decision log, and step budget itself. Its
default offline run handles this goal: “T-1042: the VPN drops every 10 minutes.
What fix does the knowledge base recommend, and how many SLA minutes remain?”
It runs `search_kb`, `lookup_tickets`, and `calculator`, then deliberately
logs a `budget_exceeded` event with `reason=max_steps` when the three-call
budget is reached. It responds with a deterministic fallback built only from
successful tool results. The offline demo requires no API key. Use `--live` to
run the goal through the configured model in `backend/.env`:

```powershell
Set-Location backend
uv run python playground/day14_handbuilt_agent.py
uv run python playground/day14_handbuilt_agent.py --live --max-steps 8
```

The LangGraph ticket approval demo looks up a sample ticket and pauses at a
human-approval node. Its async SQLite checkpointer stores the pending state in
`backend/.cache/ticket_approval_checkpoints.sqlite`. Reuse the same thread ID
with `--feedback` in a later run to resume it. Unknown ticket IDs pause and ask
the reviewer for verified details:

```powershell
Set-Location backend
uv run python playground/ticket_human_approval_agent.py --thread-id ticket-demo-1 --ticket-id T-9999 --question "Can you update me?"
uv run python playground/ticket_human_approval_agent.py --thread-id ticket-demo-1 --feedback "Verified: ticket is open, priority P2."
```

For a known ticket, the feedback can be `approve`, `reject`, or replacement
wording.

The standalone ticket RAG ingests every `id,text` row from
`data/raw/tickets.csv` into its own persistent Chroma collection using cosine
similarity and Sentence Transformers embeddings. It retrieves candidates,
reranks them with a Hugging Face cross-encoder, and uses the configured chat
model to answer the command-line query. Run `uv sync` once from `backend`;
the first run downloads the embedding and reranker models and requires an LLM
key in `backend/.env`:

```powershell
Set-Location backend
uv run python playground/ticket_rag_v2.py "Which tickets mention VPN connection problems?"
```

Use `--csv path\to\tickets.csv` to provide another CSV with `id` and `text`
columns. The index is stored separately at `backend/.cache/ticket_rag_v2_chroma`.

The callback-based variant uses its own Chroma collection and disables
LangSmith/LangChain tracing. It logs token counts and an estimated USD cost
for supported model names to `backend/.cache/ticket_rag_costs.jsonl`:

```powershell
Set-Location backend
uv run python playground/ticket_rag_callback_costlogger.py "Which tickets mention VPN connection problems?"
```

Update the script's example model rates if provider pricing changes. Unknown
models or missing token-usage data are logged without a cost estimate.

The traced variant first classifies account-access queries and returns a
generic LLM response for those; other queries use Chroma retrieval, cross-encoder
reranking, and a grounded LLM response. A named `RunnableBranch` selects the
path, and a deterministic final runnable checks that the answer is non-empty
and that any ticket citations came from retrieved results. LangChain runs are
sent to the `atlas-copilot` agent's `local` environment using the LangSmith
settings in `backend/.env`. Trace inputs and outputs are hidden because ticket
records can contain personal information.

```powershell
Set-Location backend
uv run python playground/ticket_rag_langsmith_tracing.py "Which tickets mention VPN connection problems?"
```

For an overall cost comparison, run the same query once with the higher-cost
`gpt-5.1` classifier and once with the cheaper `gpt-4o-mini` classifier. The
reported totals include both the classifier and the answer model, so comparison
mode makes two answer-model calls:

```powershell
uv run python playground/ticket_rag_langsmith_tracing.py "Which tickets mention VPN connection problems?" --compare-classifiers
```

The script defaults to `gpt-4o-mini` for a single run. Override it with
`--classifier-model`; comparison models can be changed with
`--expensive-classifier-model` and `--cheap-classifier-model`. `gpt-5.1-mini`
is not included in the current pricing table, so the comparison uses `gpt-5.1`.
Cost totals are estimates based on the script's standard and cached token rates.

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