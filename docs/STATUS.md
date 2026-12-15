# Status

The claims platform from `docs/SPEC.md`: the pilot, built to `docs/PLAN.md`; the agent's harness from `docs/HARNESS.md`, built to `docs/PLAN_HARNESS.md`; and durable state from `docs/DURABLE.md`, built to `docs/PLAN_DURABLE.md`. All six phases of durable state are done. A swarm of claim agents and a scoreboard, from `docs/SWARM.md`, is being built to `docs/PLAN_SWARM.md`: phases 1 to 5 (GPT-6 Luna by default, the cost and time of every claim, the dispatcher in place of the queue agent, starting a dispatch from the dashboard, evaluations in the backend and the agent's service, and the Scoreboard page) are done.

## What's built

- `backend/`: FastAPI with SQLAlchemy Core. When `DATABASE_URL` is set (`npm run dev` and `npm run seed` pass `.env`), it runs on Supabase's Postgres in the `undercover` schema, with at most 4 connections. Without it, it uses SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`), as the tests do. It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording, the numbered sections of the wording and the claims manual, and the claim agent's instructions (`backend/instructions/claim.md`). It keeps each dispatch: its N, model and reasoning effort, its claims, and whether it is running, finished or stopped. Its summary, model cost and time are worked out from the records when asked. Seeding also stores both labelled sets from `data/evals/` (the queue's 25 claims and the 25 held-out claims, each with its five `tiny`) in `labelled_claims`, and the handlers' decisions in `handler_decisions`; no claim operation reads them. An evaluation works copies of a set's claims, such as `CLM-1007-E4`, made by `open_evaluation`: the queue leaves them out, `sign_off_claim` refuses them (409), and `get_claim` shows their `evaluation_id`. `backend/scoring.py` scores each evaluation from the records with the lab's measures, a claim the agent didn't decide counting as a referral. It leaves out `data/security/`.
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
  - With the Langfuse keys in `.env`, each claim is traced in a Langfuse session named by its thread, such as `CLM-1003-4e15d256`, including the work after a sign-off, and tagged with its run, such as `run-7`.
  - The agent reads `.env` only when started from the command line.
- `agent/harness.py`: `work_claim(claim_id, run_id)` carries a claim in progress on from its last saved step, or starts a waiting claim in a new thread, each claim graph in a context of its own. A claim whose agent fails with an error, or stops without a decision, is released as before; a rate limit or a timeout is left to the dispatcher. Once the work on an evaluation's copy ends, its thread's saved progress is deleted, so an approval held for sign-off counts as finished.
- `agent/dispatcher.py`: the dispatcher, for a dispatch (`dispatch`) or an evaluation of a labelled set's copies (`evaluate`), a LangGraph graph with no model, in the style of `labs/week2day4.ipynb`. `list_claims` lists every claim in progress, then every waiting claim, oldest submitted first, leaving out any the service is resuming, and records the dispatch with `open_dispatch`. One `Send` per claim runs `work_claim` with up to N at once (`max_concurrency`). A rate limit or timeout waits and carries the claim on as the same attempt, up to three tries; after that the claim stays in progress for the next dispatch. A claim put back in the queue after an error is tried once more. `finish_run` marks the dispatch finished once every claim agent has finished.
- Each claim run gets its own `PostgresSaver` on the process's pool: up to 4 connections in the agent's service, 2 for the command line, and a claim agent waits for a free one rather than fail.
- `agent/service.py`: the agent's service, FastAPI on port 8002. `start_dispatch` (N) and `start_evaluation` (the set, `tiny` and N) answer 202 at once and run the dispatcher in the background with up to N claim agents at once; while a dispatch or evaluation is running, another start gets 409. When the service starts, it marks any dispatch or evaluation left running from before as stopped; the next dispatch carries on the queue's claims, and never an evaluation's copies. `resume_claim` answers at once and carries the claim on in the background, only if it is paused for a sign-off that has now been given; the dispatcher leaves out a claim being resumed.
- `backend/agent_service.py`: the backend's calls to the agent's service. A start passes on the service's refusal, or says "The agent's service isn't running. Start it with npm run dev." if it can't be reached.
- `dashboard/`: React, Vite and TypeScript in the brand from `docs/BRAND.md`, light and dark. It has five pages, on hash routes:
  - The queue (`#/`): a start form (claim agents at once, 1 to 25, 3 to start with, and "Start dispatch", off while a dispatch is running, with the reason if a start is refused), the latest dispatch (each of its claims and where it stands, its model cost and time, and once it has finished, a summary from the records) above every claim and where it stands, both refreshing every two seconds.
  - A claim (`#/claims/CLM-1001`) in full: the policy, the customer's earlier claims, the agent's decision and payment, and its steps as it works (refreshing every second). When a payout over the limit is waiting, a "Sign off" panel appears. After a sign-off it shows who signed off and when while the agent pays. A claim left for a handler shows "Left for a handler" in Crimson. An evaluation's copy says so, links to its evaluation, and has no sign-off.
  - The Scoreboard (`#/scoreboard`): a form to start an evaluation (the evaluation or held-out set, all 25 or the tiny five, and claim agents at once from 1 to 25), and the evaluations newest first with each one's set, state and measures: decision accuracy, accuracy, the cost of mistakes, straight-through, model cost and time per claim, and run time. It refreshes every two seconds.
  - An evaluation (`#/evaluations/4`): its measures, and each copy with the handler's decision and payout beside the agent's, each miss marked in Crimson, and its mistake cost, model cost and time, linked to the copy's page.
  - The agent's instructions (`#/instructions`), read only, under "Working a claim".
- `e2e/`: Playwright tests on their own SQLite database (`e2e/undercover-e2e.db`) and ports (backend 8001, dashboard 5174), seeded fresh each run, with a stand-in for the agent's service on port 8003 that records every request with its path and body. So `npm run check` never touches Supabase or the services of `npm run dev`.

## Commands

- `npm run dev`: starts the backend (port 8000, on Supabase from `.env`), the agent's service (port 8002) and the dashboard (http://localhost:5173). The backend seeds the database if it has no tables.
- `npm run seed`: resets the queue on Supabase, with every claim waiting, stores the labelled sets, and clears the runs, the evaluations and the agent's saved threads. The swarm's tables and columns need a reseed on a database seeded before them. A decided claim is final, so reseed to run the queue again.
- `uv run -m agent CLM-1001`: works the claims named, one at a time, with no run: carries a claim in progress on, or starts a waiting one.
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
| `start_dispatch` | `POST /api/dispatches` |
| `open_dispatch` | `POST /api/runs/dispatches` |
| `finish_run` | `POST /api/runs/{run_id}/finish` |
| `open_evaluation` | `POST /api/runs/evaluations` |
| `stop_running_runs` | `POST /api/runs/stop` |
| `get_latest_dispatch` | `GET /api/dispatches/latest` |
| `start_evaluation` | `POST /api/evaluations` |
| `list_evaluations` | `GET /api/evaluations` |
| `get_evaluation` | `GET /api/evaluations/{run_id}` |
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
| `start_dispatch` | `POST /dispatches` |
| `start_evaluation` | `POST /evaluations` |
| `resume_claim` | `POST /claims/{claim_id}/resume` |
