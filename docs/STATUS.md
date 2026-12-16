# Status

The claims platform from `docs/SPEC.md`: the pilot, built to `docs/PLAN.md`; the agent's harness from `docs/HARNESS.md`, built to `docs/PLAN_HARNESS.md`; and durable state from `docs/DURABLE.md`, built to `docs/PLAN_DURABLE.md`. All six phases of durable state are done. A swarm of claim agents and a scoreboard, from `docs/SWARM.md`, is built to `docs/PLAN_SWARM.md`, all six phases: GPT-6 Luna by default, the cost and time of every claim, the dispatcher in place of the queue agent, starting a dispatch from the dashboard, evaluations in the backend and the agent's service, the Scoreboard page, and a live run. The improver from `docs/IMPROVE.md` is built to `docs/PLAN_IMPROVE.md`, all eight phases: handlers signing in, the settings, the configuration in versions, the judge, the improver, its page, the look of the whole dashboard, and a live run.

## What's built

- **Sign-in:** handlers sign in to the dashboard with their email address and password through Supabase Auth, and every page needs a signed-in handler. The header shows who it is, with **Sign out**. `dashboard/src/auth.ts` is the only module that talks to Supabase; every request carries the session's access token. `backend/auth.py` checks it with the project's public keys (at `VITE_SUPABASE_URL`) and finds the handler by email: 401 without a valid token, 403 for an email that isn't a handler's. `sign_off_claim`, `start_dispatch` and `start_evaluation` need it. A sign-off records the signed-in handler; only Dana Whitfield can sign off over the limit, and the others see why they can't. Reads, and the agent's own writes, need no sign-in until Week 3.

- **Settings:** the Settings page (`#/settings`) shows the approval limit, the business objectives, the noise and tolerance, each round's spending limit and the claim agents at once in its evaluations, with who last changed each and when. Dana Whitfield can change them, after a confirmation; the others see why they can't. The backend keeps every change in `setting_changes` (`backend/settings.py`), and the newest is in force. They start from `data/company.json` (the approval limit) and `data/improvement.json` (the rest). The models allowed, also in `data/improvement.json`, can't be changed on the page. With `MODEL_NAME` set, that model is the only one allowed. The page also sets the appearance, light, dark or the same as the computer, which the browser remembers.
- **The approval limit** in force when a decision is recorded is kept with it, so a new limit applies only to later decisions.
- **The configuration in versions:** the claim agent's instructions, model and reasoning effort are one configuration, kept in `configurations`. Seeding makes version 1 from `backend/instructions/claim.md` with GPT-6 Luna at low, and version 1 of the improver's recipe from `backend/instructions/recipe.md`. A dispatch and an evaluation record the version they used, which is the current one, and their claim agents are built from it: the dispatcher reads it once for the run with `get_agent_configuration`, which holds no scores. With `MODEL_NAME` set, every version uses that model at `default`. A version's scores are the averages of the finished whole-set evaluations that improvement rounds ran on it. The Configuration page (`#/configuration`) shows the current version and every version with its held-out scores, and each version's page what it changed from the version it was made from (`backend/diffs.py`).
- **The judge:** `backend/judge.py` holds the one call to Jev (`typesafe/jev-1.13`) at OpenRouter's Decisions endpoint (`OPENROUTER_URL`, or `https://openrouter.ai`), with a 10 second timeout and no retries. `finish_run` grades an evaluation's claims, up to 25 at once, before it marks the run finished, and holds no database connection while it waits. Jev sees the handler's decision, reason and reference beside the agent's decision, reason and section. `grades` keeps each claim's score from 0 to 3, its letter (the most likely level, never the score rounded), the two checks as probabilities and the cost. A claim the agent didn't decide gets an F without a call. A claim the judge couldn't grade shows as not graded and is left out of the average, and with `MODEL_NAME` set nothing is graded.
- **The improver's rounds, in the backend:** `rounds` keeps each round's recipe version, a copy of the settings it started with, its stage (`first_evaluations`, `improver_working`, `change_waiting`, `evaluations`, `verdict`, `recipe_waiting`, `finished` or `stopped`), the proposal waiting, the version tried, the held-out scores before and after, the verdict and why. `round_decisions` keeps each approval and rejection, and `improver_calls` the improver's tokens and cost.
  - `backend/rounds.py`: the round's records. The agent's service writes them under `/api/runs/rounds`; a handler starts, answers and stops a round under `/api/rounds`, which needs Dana Whitfield. A proposal changes nothing until it's approved. A finished or stopped round refuses every write (409), and a version still without a verdict is then rolled back.
  - `backend/verdict.py`: our rule, which keeps a version or rolls it back.
  - `backend/spending.py`: what a round has spent (the improver, its claim agents and the judge) and what an evaluation is likely to cost. A version the round can't afford to evaluate is rolled back.
  - `backend/round_results.py`: what the improver reads. From the held-out set it holds the scores only.
- **The improver** (`agent/improver.py`): a LangChain `create_agent` on GPT-6 Luna at medium, with the lab's four tools, its recipe inside instructions written as goals, at most 30 model calls a round and one tool call at a time. It pauses at `propose_change` and `propose_recipe` with its progress saved on Supabase, so a round waiting for a handler survives a restart. A proposal the backend refuses, such as a model that isn't allowed, goes straight back to it. Its evaluations go through the dispatcher in a context of their own, on the version under test, and the dispatcher checks before each claim that the round is open with some of its limit left. An evaluation cut short is recorded as `stopped` and isn't graded. `agent/improver_api.py` is the only module that calls the round operations. Each round is one Langfuse session, `round-<id>`, and its evaluations' claims are tagged `round-<id>` too.
- `backend/`: FastAPI with SQLAlchemy Core. When `DATABASE_URL` is set (`npm run dev` and `npm run seed` pass `.env`), it runs on Supabase's Postgres in the `undercover` schema, with at most 4 connections, which requests take turns with. Without it, it uses SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`), as the tests do. It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording, the numbered sections of the wording and the claims manual, and the claim agent's configuration. It keeps each dispatch: its N, the version it used with its model and reasoning effort, its claims, and whether it is running, finished or stopped. Its summary, model cost and time are worked out from the records when asked. Seeding also stores both labelled sets from `data/evals/` (the queue's 25 claims and the 25 held-out claims, each with its five `tiny`) in `labelled_claims`, and the handlers' decisions in `handler_decisions`; no claim operation reads them. An evaluation works copies of a set's claims, such as `CLM-1007-E4`, made by `open_evaluation`: the queue leaves them out, `sign_off_claim` refuses them (409), and `get_claim` shows their `evaluation_id`. `backend/scoring.py` scores each evaluation from the records with the lab's measures, a claim the agent didn't decide counting as a referral. It leaves out `data/security/`.
- `backend/main.py` only puts the parts together: `auth.py`, `settings.py`, `configurations.py`, `claims.py` (the claims and the documents), `runs.py` (dispatches and evaluations, start to finish) and `evaluations.py` (their scores).
- The payout rules are in `backend/payout.py`, behind `work_out_payout`. It takes the benefit, the lines of the claim and what others have paid, and returns the payout with each step of the calculation. It says whether the payout is over the approval limit in the settings.
- The sign-off rule is in the backend: `pay_claim` refuses any amount over the limit the claim was decided under ($1,000 to start with) until a handler has signed off.
  - `start_claim` saves the agent's thread id on the claim. A claim goes `waiting` → `in_progress` → `awaiting_sign_off` or `decided`.
  - `sign_off_claim` records who signed off and when, and puts the claim back `in_progress` with a step "Signed off by …". Once that is saved, it tells the agent's service (`UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`) so the agent can pay. The sign-off stands if the service can't be reached.
  - The payment records the sign-off.
  - A repeat of a decision or a payment already recorded counts as done and returns the claim; a different one is refused with a 409.
  - When work on a claim fails with an error, `release_claim` puts it back to `waiting` the first time and to `needs_handler` the second. An approval recorded but not paid goes to `awaiting_sign_off` for a handler to check and sign off.
- `agent/graph.py`: the claim agent, a hand-written LangGraph graph on OpenRouter (its version's model and reasoning effort). Each model reply's tokens and cost, as OpenRouter reports them, are recorded with `record_model_call`, and each stretch of the agent's work on a claim with `record_claim_work`, leaving out any wait for a sign-off. Both carry the run the claim was worked in, or none, and each claim's Langfuse trace is tagged `run-<id>`.
  - The model's node retries a failed call twice and stops after 30 model calls. Its tools (`agent/tools.py`) reach the backend's API only: `get_claim`, `get_policy`, `get_customer`, `list_sections`, `read_section`, `calculate_payout` and `record_decision`. Refusals go back to the model. It looks up the sections of the wording and the manual it needs rather than reading whole documents.
  - After the model finishes, `check` reads the claim. An approval waiting for sign-off goes to `sign_off`, which waits with `interrupt()`. An approval in progress goes to `pay`, straight away or once signed off. The graph never applies the limit itself.
  - Progress is saved after every step by the Postgres checkpointer in the `undercover` schema (`durability="sync"`, at most 2 connections per process), or in memory without `DATABASE_URL`.
- `agent/main.py`: the entry points.
  - `start(claim_id, thread_id)` works a claim in a new thread.
  - `carry_on(claim_id)` picks a claim back up in its saved thread. It resumes after a sign-off, carries on from the last step after a stop, or does nothing while the claim still waits for its sign-off.
  - Each claim graph is built from a version of the configuration, the run's or the current one, and posts each step as it works.
  - With the Langfuse keys in `.env`, each claim is traced in a Langfuse session named by its thread, such as `CLM-1003-4e15d256`, including the work after a sign-off, and tagged with its run, such as `run-7`.
  - The agent reads `.env` only when started from the command line.
- `agent/harness.py`: `work_claim(claim_id, run_id)` carries a claim in progress on from its last saved step, or starts a waiting claim in a new thread, each claim graph in a context of its own. A claim whose agent fails with an error, or stops without a decision, is released as before; a rate limit or a timeout is left to the dispatcher. Once the work on an evaluation's copy ends, its thread's saved progress is deleted, so an approval held for sign-off counts as finished.
- `agent/dispatcher.py`: the dispatcher, for a dispatch (`dispatch`) or an evaluation of a labelled set's copies (`evaluate`), a LangGraph graph with no model, in the style of `labs/week2day4.ipynb`. `list_claims` lists every claim in progress, then every waiting claim, oldest submitted first, leaving out any the service is resuming, and records the dispatch with `open_dispatch`. One `Send` per claim runs `work_claim` with up to N at once (`max_concurrency`). A rate limit or timeout waits and carries the claim on as the same attempt, up to three tries; after that the claim stays in progress for the next dispatch. A claim put back in the queue after an error is tried once more. `finish_run` marks the dispatch finished once every claim agent has finished.
- Each claim run gets its own `PostgresSaver` on the process's pool: up to 4 connections in the agent's service, 2 for the command line, and a claim agent waits for a free one rather than fail.
- `agent/service.py`: the agent's service, FastAPI on port 8002. `start_dispatch` (N) and `start_evaluation` (the set, `tiny` and N) answer 202 at once and run the dispatcher in the background with up to N claim agents at once. `start_round` and `decide_proposal` do the same for a stretch of the improver's work. One of these runs at a time, and another start gets a 409 that says what is running, such as "Round 3's improver is working."; a round waiting for a handler leaves the service free. A round whose improver fails is stopped, with the reason. When the service starts, it marks any dispatch, evaluation or working round left from before as stopped; the next dispatch carries on the queue's claims, and never an evaluation's copies. `resume_claim` answers at once and carries the claim on in the background, only if it is paused for a sign-off that has now been given; the dispatcher leaves out a claim being resumed.
- `backend/agent_service.py`: the backend's calls to the agent's service. A start passes on the service's refusal, or says "The agent's service isn't running. Start it with npm run dev." if it can't be reached.
- `dashboard/`: React, Vite and TypeScript in the brand from `docs/BRAND.md`, light and dark. Every page is made of the same parts: `PageHeader`, `DataTable` (numbers right-aligned, columns that stay still as rows change), `StatusBadge` (a color and a word), `Button`, `ConfirmDialog`, and the loading, empty and error states in `Notice.tsx`. A page keeps its rows while it refreshes, and when a refresh fails it says so at the foot of the window. It never starts a refresh while the last one is still on its way. Its pages are on hash routes:
  - The queue (`#/`): a panel to start a dispatch (claim agents at once, 1 to 25, 3 to start with, and "Start dispatch", off while a dispatch is running, with the reason if a start is refused), the latest dispatch (each of its claims and where it stands, its model cost and time, and once it has finished, a summary from the records) above every claim and where it stands, both refreshing every two seconds.
  - A claim (`#/claims/CLM-1001`) in full: the policy, the customer's earlier claims, the agent's decision and payment, and its steps as it works (refreshing every second). When a payout over the limit is waiting, a "Sign off" panel appears, with the button for a handler who can sign off over the limit and the reason for one who can't. After a sign-off it shows who signed off and when while the agent pays. A claim left for a handler shows "Left for a handler" in Crimson. An evaluation's copy says so, links to its evaluation, and has no sign-off.
  - The Scoreboard (`#/scoreboard`): a form to start an evaluation (the evaluation or held-out set, all 25 or the tiny five, and claim agents at once from 1 to 25), and the evaluations newest first with each one's set, state and measures: decision accuracy, accuracy, the cost of mistakes, straight-through, the average grade, model cost and time per claim, and run time. It refreshes every two seconds.
  - An evaluation (`#/evaluations/4`): its measures, and each copy with the handler's decision and payout beside the agent's, each miss marked in Crimson, and its mistake cost, grade, the judge's two checks, model cost and time, linked to the copy's page. The judge's cost is shown apart from the claim agent's.
  - Improvement (`#/improvement`): the newest round with its steps as they happen and what it has spent, refreshing every three seconds, and **Start round** or **Stop round**. A proposal waiting shows the improver's reason, the model before and after and the diff, with **Approve** and **Reject** (which needs a reason), each confirmed in a dialog. Below are the held-out accuracy and grade of each version tried, as two small SVG charts with the objective marked, every round with its scores before and after, its verdict and cost, every approval and rejection, and the versions of the recipe. A handler who can't sign off over the limit can follow a round and sees why they can't act on it.
  - The configuration (`#/configuration`), its versions (`#/configuration/2`) and the settings (`#/settings`), as above.
- `e2e/`: Playwright tests on their own SQLite database (`e2e/undercover-e2e.db`) and ports (backend 8001, dashboard 5174), seeded fresh each run, with a stand-in for the agent's service on port 8003 that records every request with its path and body, one for Supabase Auth on port 8004 that signs tokens with its own key, and one for the judge on port 8005. Each spec signs in through the sign-in page. So `npm run check` never touches Supabase or the services of `npm run dev`.

## Commands

- `npm run dev`: starts the backend (port 8000, on Supabase from `.env`), the agent's service (port 8002) and the dashboard (http://localhost:5173). The backend seeds the database if it has no tables.
- `npm run seed`: resets the queue on Supabase, with every claim waiting, stores the labelled sets, and clears the runs, the evaluations and the agent's saved threads. New tables and columns need a reseed on a database seeded before them. A decided claim is final, so reseed to run the queue again.
- `uv run -m agent CLM-1001`: works the claims named, one at a time, with no run: carries a claim in progress on, or starts a waiting one.
- `npm run check`: every check. It needs no `.env`.

## The last runs

On December 16, 2026, after one `npm run seed`, on Supabase with GPT-6 Luna, started on the dashboard in a browser driven by the project's own Playwright, as the MCP server's was in use. Dana Whitfield was signed in unless it says otherwise.

| Version | What it changed | Evaluation set, accuracy | Held-out accuracy | Held-out grade | Cost per claim | Time per claim | Verdict |
|---|---|---|---|---|---|---|---|
| 1 | The claim agent as it was | 80% | 86% | 1.67 | $0.0011 | 119 s | Current |
| 2 | A rewrite of the instructions | 96% | 92% | 1.47 | $0.0011 | 106 s | Rolled back: the grade fell by more than the tolerance |
| 3 | Six small edits | 88% | 90% | 1.76 | $0.0011 | 106 s | Rolled back: nothing improved by more than the noise |

The held-out scores are averages of two runs.

- **Round 1 failed, and showed two faults, now fixed.** Two of version 1's first evaluations finished, then the backend jammed in the third. Over 40 requests at once took all the backend's worker threads waiting for its 4 connections, which left no thread for the requests that had one, until the waits timed out after 120 seconds. Requests now wait for their turn without a thread (`turn` in `backend/db.py`). Every claim in the evaluation had timed out, and the dispatcher never reached `finish_run`, so the round stopped with an error. It now finishes a run even when every claim in it times out. The dashboard also leaves out a refresh while the last one is still on its way.
- **Round 2** used the two finished evaluations, ran the missing one and proposed a change 2 minutes 31 seconds after it started. It was rejected, with a reason, for repeating its rules; a new proposal came 17 seconds later and was approved as version 2. After three evaluations it was rolled back. The improver then proposed recipe version 2, which asks for a few general rules, small edits and a check on the grade, and it was approved.
- **Round 3** followed recipe version 2, needed no first evaluations, and made version 3, rolled back too. Recipe version 3 was approved.
- **How far version 1's two held-out runs differed,** beside the noise and the tolerance:

| Measure | The two runs | Difference | Noise | Tolerance |
|---|---|---|---|---|
| Accuracy | 84% and 88% | 4 points | 10 points | 10 points |
| Grade | 1.63 and 1.71 | 0.08 | 0.15 | 0.15 |
| Cost per claim | $0.00108 and $0.00109 | 1% | 15% | 100% |
| Time per claim | 132 s and 106 s | 20% | 15% | 25% |

- **A dispatch at N=25** (run 11) ran on version 1, the current one, in 2 min 3 s for $0.0271: 17 approved, 5 declined and 3 referred, with CLM-1003, CLM-1008 and CLM-1011 waiting for sign-off.
- **Who can do what:** Marcus Oyelaran couldn't sign off CLM-1011 or change the settings, on the pages or through the API (403), each with the reason. Dana Whitfield signed off CLM-1011, and it was paid $1,150 2 seconds later.
- **Langfuse:** the observations API, filtered on the session, found each round's improver in one session: 4 traces in `round-2` and 3 in `round-3`.
- **The design review:** a fresh reviewer went through every page in light and dark. We fixed its five main points (the navigation now marks the page you're on, claim pages included; the rounds table, two Scoreboard columns, the steps of a closed round and the note of a failed one are clearer) and its smaller ones. We kept Crimson for a version rolled back. Version 1's "Proposed by" reads "Seeding" until the next reseed, then "Original setup".
- **What it cost:** $0.2934 by our records (round 1 $0.0604, round 2 $0.1198, round 3 $0.0861, the dispatch $0.0271), and $0.2935 by the OpenRouter key's usage. The improver itself was $0.0065 of it, and the judge $0.0068.

## Known limits

- Time per claim differed by 20% between two runs of the same version, more than its 15% noise, so a version could be kept only because its runs happened to be faster. A wider noise for time on the Settings page, such as 30%, avoids it.
- The noise is wide beside the gains the improver makes: versions 2 and 3 were each 4 to 6 points more accurate on 25 held-out claims, which is one or two claims.
- Version 1's instructions say a payout over $1,000 waits for a sign-off, whatever the limit in the settings. The backend applies the limit, so only the wording is out of date.
- A handler can only sign off; rejecting a held payout comes later.
- There's no way yet for a handler to decide a claim left for them.
- The first sign-off after the agent's service starts takes a little longer while its connections open.
- At N=25, claims take about three times as long as at N=3, waiting on round trips to Supabase, about 105 ms each from this Mac, through the backend's 4 connections.
- Work killed with `kill -9` isn't counted in a claim's time: a stretch of work is recorded when it ends.
- When `npm run dev` stops because one part died, uvicorn's reloader for the backend can hang on port 8000 after the two SIGTERMs `concurrently` sends. Stop it with `kill -9 $(lsof -ti tcp:8000)` before starting again.

## The API

The backend:

| Operation | Route |
|---|---|
| `health` | `GET /api/health` |
| `get_signed_in_handler` | `GET /api/me` |
| `get_settings` | `GET /api/settings` |
| `change_settings` | `POST /api/settings` |
| `list_claims` | `GET /api/claims` |
| `get_claim` | `GET /api/claims/{claim_id}` |
| `get_policy` | `GET /api/policies/{policy_id}` |
| `work_out_payout` | `POST /api/policies/{policy_id}/payout` |
| `get_customer` | `GET /api/customers/{customer_id}` |
| `get_policy_wording` | `GET /api/policy-wording` |
| `list_handlers` | `GET /api/handlers` |
| `list_versions` | `GET /api/configurations` |
| `get_version` | `GET /api/configurations/{version}` |
| `get_agent_configuration` | `GET /api/configurations/{version}/agent` |
| `list_recipes` | `GET /api/recipes` |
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
| `start_round` | `POST /api/rounds` |
| `list_rounds` | `GET /api/rounds` |
| `get_round` | `GET /api/rounds/{round_id}` |
| `decide_proposal` | `POST /api/rounds/{round_id}/decision` |
| `stop_round` | `POST /api/rounds/{round_id}/stop` |
| `open_round` | `POST /api/runs/rounds` |
| `get_round_work` | `GET /api/runs/rounds/{round_id}` |
| `record_round_stage` | `POST /api/runs/rounds/{round_id}/stage` |
| `record_proposal` | `POST /api/runs/rounds/{round_id}/proposal` |
| `record_round_decision` | `POST /api/runs/rounds/{round_id}/decisions` |
| `get_round_spending` | `GET /api/runs/rounds/{round_id}/spending` |
| `check_round_spending` | `POST /api/runs/rounds/{round_id}/evaluation-check` |
| `record_verdict` | `POST /api/runs/rounds/{round_id}/verdict` |
| `record_improver_call` | `POST /api/runs/rounds/{round_id}/improver-calls` |
| `read_round_results` | `GET /api/runs/rounds/{round_id}/results` |
| `finish_round` | `POST /api/runs/rounds/{round_id}/finish` |
| `stop_interrupted_rounds` | `POST /api/runs/rounds/stop` |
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
| `start_round` | `POST /rounds` |
| `decide_proposal` | `POST /rounds/{round_id}/decision` |
| `stop_round` | `POST /rounds/{round_id}/stop` |
| `resume_claim` | `POST /claims/{claim_id}/resume` |
