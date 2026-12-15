# Status

The claims platform from `docs/SPEC.md`: the pilot, built to `docs/PLAN.md`; the agent's harness from `docs/HARNESS.md`, built to `docs/PLAN_HARNESS.md`; and durable state from `docs/DURABLE.md`, built to `docs/PLAN_DURABLE.md`. All six phases of durable state are done. A swarm of claim agents and a scoreboard, from `docs/SWARM.md`, is being built to `docs/PLAN_SWARM.md`: phase 1 (GPT-6 Luna by default, and the cost and time of every claim) is done.

## What's built

- `backend/`: FastAPI with SQLAlchemy Core. When `DATABASE_URL` is set (`npm run dev` and `npm run seed` pass `.env`), it runs on Supabase's Postgres in the `undercover` schema, with at most 4 connections. Without it, it uses SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`), as the tests do. It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording, the numbered sections of the wording and the claims manual, and the agent's two sets of instructions (`backend/instructions/queue.md` for running the queue, `backend/instructions/claim.md` for working a claim). It also keeps each run of the queue, with its cap, to-do list and summary. It never reads `data/evals/` and leaves out `data/security/`.
- The payout rules are in `backend/payout.py`, behind `work_out_payout`. It takes the benefit, the lines of the claim and what others have paid, and returns the payout with each step of the calculation. The approval limit comes from `data/company.json`.
- The sign-off rule is in the backend: `pay_claim` refuses any amount over the $1,000 limit until a handler has signed off.
  - `start_claim` saves the agent's thread id on the claim. A claim goes `waiting` → `in_progress` → `awaiting_sign_off` or `decided`.
  - `sign_off_claim` records who signed off and when, and puts the claim back `in_progress` with a step "Signed off by …". Once that is saved, it tells the agent's service (`UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`) so the agent can pay. The sign-off stands if the service can't be reached.
  - The payment records the sign-off.
  - A repeat of a decision or a payment already recorded counts as done and returns the claim; a different one is refused with a 409.
  - When work on a claim fails with an error, `release_claim` puts it back to `waiting` the first time and to `needs_handler` the second. An approval recorded but not paid goes to `awaiting_sign_off` for a handler to check and sign off.
- `agent/graph.py`: the claim agent, a hand-written LangGraph graph on OpenRouter (GPT-6 Luna at low reasoning, or `MODEL_NAME` with none). Each model reply's tokens and cost, as OpenRouter reports them, are recorded with `record_model_call`, and each stretch of the agent's work on a claim with `record_claim_work`, leaving out any wait for a sign-off. Both carry the run the claim was worked in, or none, and each claim's Langfuse trace is tagged `run-<id>`.
  - The model's node retries a failed call twice and stops after 30 model calls. Its tools (`agent/tools.py`) reach the backend's API only: `get_claim`, `get_policy`, `get_customer`, `list_sections`, `read_section`, `calculate_payout` and `record_decision`. Refusals go back to the model. It looks up the sections of the wording and the manual it needs rather than reading whole documents.
  - After the model finishes, `check` reads the claim. An approval waiting for sign-off goes to `sign_off`, which waits with `interrupt()`. An approval in progress goes to `pay`, straight away or once signed off. The graph never applies the limit itself.
  - Progress is saved after every step by the Postgres checkpointer in the `undercover` schema (`durability="sync"`, at most 2 connections per process), or in memory without `DATABASE_URL`.
- `agent/main.py`: the entry points.
  - `run(claim_id, thread_id)` works a claim in a new thread.
  - `carry_on(claim_id)` picks a claim back up in its saved thread. It resumes after a sign-off, carries on from the last step after a stop, or does nothing while the claim still waits for its sign-off.
  - It fetches the instructions from the backend at the start of each claim and posts each step as it works.
  - With the Langfuse keys in `.env`, each claim is traced in a Langfuse session named by its thread, such as `CLM-1003-4e15d256`, including the work after a sign-off, and each queue run in a session `run-<id>`.
  - The agent reads `.env` only when started from the command line.
- `agent/queue.py`: the queue agent, LangChain's `create_agent` on the same model.
  - Its tools are `list_waiting_claims`, `work_claim` (hands one claim to a fresh claim agent and gets back one line) and `write_todos` (stores the run's to-do list in the backend).
  - `work_claim` enforces the run's cap and releases a claim whose claim agent fails with an error, so one bad claim never stops the run.
  - Its own `MissedClaims` middleware sends it back, at most twice, if it tries to finish with a waiting claim within the cap.
  - Its final message is stored as the run's summary.
  - Every run first carries on with each claim left `in_progress` (stopped partway, or signed off while the agent was away), keeping the same thread and attempt count, and finishes a run that was stopped.
- `agent/service.py`: the agent's service, FastAPI on port 8002. `resume_claim` answers at once and carries the claim on in the background, only if it is paused for a sign-off that has now been given.
- `dashboard/`: React, Vite and TypeScript in the brand from `docs/BRAND.md`, light and dark. It has three pages, on hash routes:
  - The queue (`#/`): the agent's latest run (its to-do list, each item to do, in progress, done or left for a handler, and its summary once finished) above every claim and where it stands, both refreshing every two seconds.
  - A claim (`#/claims/CLM-1001`) in full: the policy, the customer's earlier claims, the agent's decision and payment, and its steps as it works (refreshing every second). When a payout over the limit is waiting, a "Sign off" panel appears. After a sign-off it shows who signed off and when while the agent pays. A claim left for a handler shows "Left for a handler" in Crimson.
  - The agent's instructions (`#/instructions`), read only, under "Running the queue" and "Working a claim".
- `e2e/`: Playwright tests on their own SQLite database (`e2e/undercover-e2e.db`) and ports (backend 8001, dashboard 5174), seeded fresh each run, with a stand-in for the agent's service on port 8003. So `npm run check` never touches Supabase or the services of `npm run dev`.

## Commands

- `npm run dev`: starts the backend (port 8000, on Supabase from `.env`), the agent's service (port 8002) and the dashboard (http://localhost:5173). The backend seeds the database if it has no tables.
- `npm run seed`: resets the queue on Supabase, with every claim waiting, and clears the runs and the agent's saved threads. A decided claim is final, so reseed to run the queue again.
- `uv run -m agent`: one run of the queue agent on every waiting claim, printing a line per claim and the summary. It first carries on with any claim left in progress. Needs `npm run dev` running.
- `uv run -m agent --cap 5`: the same, capped at five claims; the rest stay waiting.
- `uv run -m agent CLM-1001`: works one claim with a claim agent directly, after carrying on with any claim left in progress.
- `npm run check`: every check. It needs no `.env`.

## The last runs

On December 13, 2026, on Supabase with DeepSeek V4.1 Flash:

- After a reseed, `uv run -m agent --cap 5` worked five claims in about four minutes. CLM-1001 was approved and paid $420. CLM-1008 ($2,240) and CLM-1011 ($1,150) were approved and waited for sign-off. CLM-1018 was referred and CLM-1010 declined. The other 20 claims stayed waiting.
- Signed off on the dashboard, both held claims showed as decided and paid with the handler and the time. After speeding up the sign-off path, the latest sign-off (CLM-1003, $3,750, by Dana Whitfield) showed as paid 4.7 seconds after the click. Its Langfuse session, `CLM-1003-4e15d256`, has a trace from before the sign-off and one from after it.
- After a reseed, `uv run -m agent CLM-1001` was stopped with Ctrl-C after seven steps. The next `uv run -m agent CLM-1001` carried on in the same thread, `CLM-1001-2c745d76`, with the attempts still 0. It approved and paid $420 once, with 19 checkpoints in the thread.
- Supabase showed at most 9 connections for the postgres user during these runs, against a limit of 12.

The pilot's agent on GPT-6 Luna worked all 25 claims on December 4, 2026: 15 approvals, 6 declines and 4 referrals. The decisions haven't been scored against the handlers' decisions in `data/evals/`; that's for later.

## Known limits

- A handler can only sign off; rejecting a held payout comes later.
- There's no way yet for a handler to decide a claim left for them.
- The first sign-off after the agent's service starts takes a little longer while its connections open.

## The API

The backend:

| Operation | Route |
|---|---|
| `health` | `GET /api/health` |
| `list_claims` | `GET /api/claims` |
| `get_claim` | `GET /api/claims/{claim_id}` |
| `get_policy` | `GET /api/policies/{policy_id}` |
| `work_out_payout` | `POST /api/policies/{policy_id}/payout` |
| `get_customer` | `GET /api/customers/{customer_id}` |
| `get_policy_wording` | `GET /api/policy-wording` |
| `list_handlers` | `GET /api/handlers` |
| `get_instructions` | `GET /api/instructions` |
| `list_sections` | `GET /api/documents/{name}/sections` |
| `read_section` | `GET /api/documents/{name}/sections/{number}` |
| `start_run` | `POST /api/runs` |
| `get_latest_run` | `GET /api/runs/latest` |
| `update_todos` | `PUT /api/runs/{run_id}/todos` |
| `finish_run` | `POST /api/runs/{run_id}/finish` |
| `start_claim` | `POST /api/claims/{claim_id}/start` |
| `release_claim` | `POST /api/claims/{claim_id}/release` |
| `add_step` | `POST /api/claims/{claim_id}/steps` |
| `record_model_call` | `POST /api/claims/{claim_id}/model-calls` |
| `record_claim_work` | `POST /api/claims/{claim_id}/work` |
| `record_decision` | `POST /api/claims/{claim_id}/decision` |
| `pay_claim` | `POST /api/claims/{claim_id}/payment` |
| `sign_off_claim` | `POST /api/claims/{claim_id}/sign-off` |

The agent's service:

| Operation | Route |
|---|---|
| `health` | `GET /health` |
| `resume_claim` | `POST /claims/{claim_id}/resume` |
