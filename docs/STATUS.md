# Status

The claims platform from `docs/SPEC.md`: the pilot, built to `docs/PLAN.md`, and the agent's harness from `docs/HARNESS.md`, built to `docs/PLAN_HARNESS.md`. Durable state from `docs/DURABLE.md` is being built to `docs/PLAN_DURABLE.md`: phases 1 to 5 (the payout rules and tracing, our records on Supabase, the backend's rules for sign-off and repeats, the claim agent as a LangGraph graph, and carrying on after a restart with the agent's service) are done.

## What's built

- `backend/`: FastAPI with SQLAlchemy Core: on Supabase's Postgres in the `undercover` schema when `DATABASE_URL` is set (`npm run dev` and `npm run seed` pass `.env`), with at most 4 connections, or on SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`) without it, as in the tests. It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording, the numbered sections of the wording and the claims manual, and the agent's two sets of instructions (`backend/instructions/queue.md` for running the queue, `backend/instructions/claim.md` for working a claim). It also keeps each run of the queue, with its cap, to-do list and summary. It never reads `data/evals/` and leaves out `data/security/`.
- The sign-off rule is in the backend: `pay_claim` refuses any amount over the $1,000 limit (from `data/company.json`) until a handler has signed off. `start_claim` saves the agent's thread id on the claim. A claim goes `waiting` → `in_progress` → `awaiting_sign_off` or `decided`. `sign_off_claim` records who signed off and when, puts the claim back `in_progress` and, once that is saved, tells the agent's service (`UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`) so it can pay; the sign-off stands if the service can't be reached. The payment records the sign-off. A repeat of a decision or a payment already recorded counts as done and returns the claim; a different one is refused. When work on a claim fails, `release_claim` puts it back to `waiting` the first time and to `needs_handler` the second; an approval recorded but not paid goes to `awaiting_sign_off` for a handler to check and sign off.
- `agent/`: the claim agent, LangChain's `create_agent` on OpenRouter (DeepSeek V4.1 Flash at low reasoning, or `MODEL_NAME`). Its tools reach the backend's API only: `get_claim`, `get_policy`, `get_customer`, `list_sections`, `read_section`, `calculate_payout` (the payout rules in `backend/payout.py`, through `work_out_payout`), `record_decision` and `pay_claim`; it looks up the sections of the wording and the manual it needs rather than reading whole documents. `ModelRetryMiddleware` retries a failed model call twice, and `ModelCallLimitMiddleware` stops it after 25 model calls. It fetches its instructions from the backend at the start of each claim and posts each step as it works. The entry point is `run(claim_id, thread_id)` in `agent/main.py`. When the Langfuse keys are in `.env`, each claim is traced in a Langfuse session named by its thread, such as `CLM-1001-241e61b0`, and each queue run in a session `run-<id>`. The agent reads `.env` only when started from the command line.
- `agent/queue.py`: the queue agent, on the same model. Its tools are `list_waiting_claims`, `work_claim` (hands one claim to a fresh claim agent and gets back one line) and `write_todos` (stores the run's to-do list in the backend). `work_claim` enforces the run's cap and releases a claim whose claim agent fails or stops without a decision, so one bad claim never stops the run. Its own `MissedClaims` middleware sends it back, at most twice, if it tries to finish with a waiting claim within the cap. Its final message is stored as the run's summary.
- `dashboard/`: React, Vite and TypeScript in the brand from `docs/BRAND.md`, light and dark. Three pages, on hash routes: the queue (`#/`), with the agent's latest run (its to-do list, each item to do, in progress, done or left for a handler, and its summary once finished) above every claim and where it stands, both refreshing every two seconds; a claim (`#/claims/CLM-1001`) in full, with the policy, the customer's earlier claims, the agent's decision and payment, its steps as it works (refreshing every second), and a sign-off panel when a payout over the limit is waiting; and the agent's instructions (`#/instructions`), read only, under "Running the queue" and "Working a claim". A claim left for a handler shows "Left for a handler" in Crimson.
- `e2e/`: Playwright tests on their own database (`e2e/undercover-e2e.db`) and ports (backend 8001, dashboard 5174), seeded fresh each run, so `npm run check` never touches the data of `npm run dev`.

## Commands

- `npm run dev`: starts the backend (port 8000, on Supabase from `.env`), the agent's service (port 8002) and the dashboard (http://localhost:5173). The backend seeds the database if it has no tables.
- `npm run seed`: resets the queue on Supabase.
- `uv run -m agent`: one run of the queue agent on every waiting claim, printing a line per claim and the summary. Needs the backend running.
- `uv run -m agent --cap 5`: the same, capped at five claims; the rest stay waiting.
- `uv run -m agent CLM-1001`: works one claim with a claim agent directly.
- `uv run -m backend.seed`: resets the queue, with every claim waiting, and clears the runs. A decided claim is final, so reseed to run the queue again. A database made before the harness has no `runs` table, so reseed once after updating.
- `npm run check`: every check.

## The last runs

On December 9, 2026, after a reseed, `uv run -m agent --cap 5` on DeepSeek V4.1 Flash worked CLM-1001 to CLM-1005 in about 90 seconds: five approvals, four paid ($1,429.00) and CLM-1003 ($3,750.00) waiting for sign-off. The to-do list went from to do to in progress to done one claim at a time, and the other 20 claims stayed waiting. Each claim agent read wording sections 1, 9 and 10, the section for its benefit, and manual sections 5, 6, 7 and 9. On its own, `uv run -m agent CLM-1019` referred that claim as the customer's third in 12 months, noting it appears payable at $210.

On December 4, 2026, the pilot's agent on GPT-6 Luna worked all 25 claims: 15 approvals, 6 declines and 4 referrals. The decisions haven't been scored against the handlers' decisions in `data/evals/`; that's for later.

## Known limits

- A claim left `in_progress` by a crash of the whole process or Ctrl-C stays there until the next seed, and a run stopped that way has no summary. Surviving a crash is durable state, for a later build.
- There's no way yet for a handler to decide a claim left for them.

## The API

| Operation | Route |
|---|---|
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
| `release_claim` | `POST /api/claims/{claim_id}/release` |
| `start_claim` | `POST /api/claims/{claim_id}/start` |
| `add_step` | `POST /api/claims/{claim_id}/steps` |
| `record_decision` | `POST /api/claims/{claim_id}/decision` |
| `pay_claim` | `POST /api/claims/{claim_id}/payment` |
| `sign_off_claim` | `POST /api/claims/{claim_id}/sign-off` |
