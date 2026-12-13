# Plan: approvals that wait, and work that survives a restart

The brief in `docs/DURABLE.md`: the payout rules in the backend with a tool for the claim agent, every claim traced in Langfuse, our records on Supabase, a sign-off that picks the claim back up and pays it, work that carries on after a restart, and nothing decided or paid twice.

SIDENOTE: For consistency with the course, please read `labs/week2day3.ipynb` and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

Six phases. The payout rules and the tracing come first, as the brief asks: they improve the agent we have today, and with tracing in place we can watch everything after it. Then the move to Supabase, with no change to what the product does. Then the backend's new rules for sign-off and repeats, tested on their own. Then the claim agent as a graph, then carrying on after a restart and the agent's service, then a live run and the documents.

## Decisions that shape the build

- **The claim agent is the lab's graph, with the product's tools.** In the lab, the graph has five nodes: `agent`, `tools`, `decide`, `approval` and `pay`. Ours has the same shape:

  ```
  START → agent ⇄ tools
            ↓ (no more tool calls)
          check ──→ sign_off ──→ pay → END
            │  └──────────────────↗
            └──→ END (a decline, a referral, or no decision)
  ```

  - `agent` calls the model with the tools.
  - `tools` is LangGraph's `ToolNode`.
  - `check` asks the backend where the claim stands.
  - `sign_off` waits for a handler with `interrupt()`.
  - `pay` pays through the backend.

  One difference from the lab: the lab's `decide` node turns the agent's work into a decision with structured output. Ours keeps the `record_decision` tool, because the brief takes away only `pay_claim` and the backend's refusals (such as "a decline has a payout of $0") go back to the model to put right. A replayed tool call also sends exactly the same decision again, which the backend can recognize as a repeat. A model asked to decide again might not.
- **The backend decides whether a claim needs sign-off; the graph never applies the limit.** `check` reads the claim from the backend. If it is `awaiting_sign_off`, the graph goes to `sign_off`. If it is an approval still in progress, it goes to `pay`. Otherwise it ends. `sign_off` first asks the backend whether a handler has already signed off, and only calls `interrupt()` if not. That covers a handler who signs off in the few seconds before the graph reaches the pause. As in the lab, code before the interrupt runs again on resume, so the node only reads.
- **What the middleware did, the graph does.**
  - Each step is posted to the claim as the graph streams, for the first run and for every resume.
  - Refusals come back to the model as tool results, as today.
  - The state counts model calls, and the `agent` node raises an error past 30, which counts as a failure.
  - A failed model call is retried by a LangGraph `RetryPolicy` on the `agent` node (two retries, as today).

  The queue agent stays on `create_agent` with its middleware.
- **A thread for each attempt, saved on the claim.** When the agent starts a claim, it makes a thread id such as `CLM-1003-1a2b3c4d`. `start_claim` saves that id on the claim. A restart finds the thread again from the claim, so the agent carries on with the same thread and the same attempt. A claim that fails with an error is released as today, with one more attempt, and its next start gets a new thread, so it starts afresh. The Langfuse session id is the thread id, which names both the claim and the thread.
- **The backend makes repeats safe.** A step can run again after a restart, so the backend treats a repeat as done:
  - `record_decision` with exactly the decision already recorded returns the claim, even once it's decided. A different decision is still refused (409).
  - `pay_claim` for a claim already paid that amount returns the claim. A different amount is still refused.
  - The payment table still has one row per claim.
- **A sign-off records, then wakes the agent.**
  - `sign_off_claim` records who signed off and when on the claim, and moves it from `awaiting_sign_off` to `in_progress`. It no longer pays.
  - Once the sign-off is committed, a background task posts the claim id to the agent's service (`UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`). The handler doesn't wait for the payment, and if the service can't be reached the sign-off still stands.
  - `pay_claim` accepts a payout over the limit only when the claim has a sign-off, and the payment records who signed off and when. Everything else about the rule stays: no sign-off, no payment over $1,000, whatever the agent sends.
- **The agent's service** is `agent/service.py`, a small FastAPI app on port 8002 that `npm run dev` starts beside the backend and the dashboard. It has one operation, `resume_claim`. It answers at once and, in a background task, resumes the claim's thread if the thread is paused at `sign_off`. If the thread isn't paused yet, the running graph finds the sign-off itself when it reaches `sign_off`, so the service has nothing to do.
- **Every run of the agent first carries on.** `uv run -m agent`, with or without a claim id, starts by carrying on every claim left `in_progress`. That means each claim stopped partway, and each claim signed off while the agent was away. For each one it reads the thread:
  - paused at the sign-off: resume it with the sign-off
  - stopped between steps: `invoke(None)` to carry on from the last checkpoint
  - no checkpoint yet: start the graph on the same thread

  Then, if the latest queue run has no finish time, it is finished with a summary saying it was stopped and this run carried on. After that, the new run goes ahead as today.
- **Progress is saved after every step** with `PostgresSaver` and `durability="sync"`, in the `undercover` schema on Supabase, as in the lab. It's synchronous, for Windows. Tests use LangGraph's `InMemorySaver`, and a test simulates a restart by building a new graph on the same saver.
- **The database through SQLAlchemy Core.**
  - The tables are defined once with SQLAlchemy, and every query is written once.
  - With `DATABASE_URL` in the environment, the engine is Postgres (psycopg) with `search_path=undercover`. Without it, the engine is SQLite at `UNDERCOVER_DB`, as today.
  - `npm run dev` passes `.env` to the backend with `uv run --env-file .env`, and a new `npm run seed` seeds the same way. The tests and the end-to-end servers never get `.env`.
  - The agent loads `.env` in its entry points (the command line and the service), not when it's imported, so `DATABASE_URL` can't leak into the tests.
  - A reseed on Postgres also empties the checkpointer's tables, so no old thread survives it.
- **Four connections at most in each process.**

  | Process | Connections | Pool |
  |---|---|---|
  | backend | up to 4 | SQLAlchemy |
  | agent's service | up to 2 | psycopg pool |
  | `uv run -m agent` | up to 2 | psycopg pool |

  That's 8 at most, under the brief's 12 and the free plan's 15. Supabase's own `pg_net` worker also connects as postgres, which is why the agent's pools are 2 rather than 4.
- **The payout rules live in `backend/payout.py`**, from `labs/week2day1_payout.py`, with the approval limit taken from `data/company.json`. A new operation, `work_out_payout` (`POST /api/policies/{policy_id}/payout`), takes the benefit, the lines and the amount others paid, all required. The claim agent's `calculate_payout` tool calls it.
- **Langfuse** traces each call into the graph with LangChain's `CallbackHandler`. The thread id goes in as `langfuse_session_id`, so the work before and after a sign-off is in one session. Tracing is on only when the Langfuse keys are in the environment, so the tests need no network.

## Phase 1: The payout rules and tracing

**Builds:**
- `backend/payout.py` with the rules from the lab, using `PAYOUT_LIMIT` from `data/company.json`
- The `work_out_payout` operation
- The claim agent's `calculate_payout` tool
- The claim instructions telling the agent to work out every approval's payout with the tool
- Langfuse tracing on the claim agent and the queue agent, with each claim in a session named by its thread

The claim agent is still `create_agent` in this phase.

**Why first:** the brief asks for these first. They improve the agent we already run, and they are small enough to check on their own before the bigger changes. With tracing on, every later live run can be read in Langfuse.

- [x] Tests of the payout operation: a trip delay under the limit with the deductible; a baggage claim with a per-item limit and Electronics Plus; a payout over $1,000 marked `needs_sign_off`; an unknown policy returns 404
- [x] The route rules test still passes: `work_out_payout` has an `operation_id`, a one-line docstring and no optional inputs
- [x] A test on a stub model: the claim agent calls `calculate_payout`, the result comes back as a step on the claim, and the approval is recorded with that payout
- [x] A test shows the Langfuse handler is passed with the thread id as `langfuse_session_id` when the keys are set, and nothing is traced without them
- [x] After a reseed, `uv run -m agent CLM-1001` on the real model calls `calculate_payout` and records $420.00 (about a cent), and Langfuse's API lists a session for that claim's thread with its trace. Done December 13: $420.00 approved and paid after `calculate_payout` added the hotel, meals and taxis, in 17 seconds; session `CLM-1001-241e61b0` holds one trace of 65 observations, read through the v2 observations API (Langfuse Cloud removed the v3 traces API on November 16, 2026)
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 2: Our records on Supabase

**Builds:**
- `backend/db.py` on SQLAlchemy Core: the tables as SQLAlchemy `Table`s, an engine for Postgres or SQLite, and every query in `backend/main.py` and `backend/seed.py` rewritten once in Core
- The `undercover` schema on Postgres
- `npm run seed`
- `.env` passed to the backend by `npm run dev`
- `load_dotenv` moved to the agent's entry point
- `sqlalchemy` in the project's dependencies

Nothing the product does changes.

**Why now:** the checkpointer and the new rules both need the hosted database. Moving the records first, with the product's behavior unchanged, means any problem in this phase is a database problem and nothing else. The existing tests show nothing broke.

- [x] Every existing test passes on SQLite, with `.env` moved out of the way. Two tests that changed the database directly now do it through SQLAlchemy; a root `conftest.py` keeps `DATABASE_URL` and the Langfuse keys out of every test
- [x] A test shows the backend uses SQLite when `DATABASE_URL` isn't set
- [x] `npm run seed` seeds Supabase: `undercover.claims` has 25 claims, all `waiting`, and `public` has none of our tables. Checked with read-only SELECTs through the backend's own connection, because the project's Supabase MCP server still needs authenticating with `/mcp`; to be checked again through it in phase 6
- [x] With `npm run dev`, `curl http://localhost:8000/api/claims` returns the 25 claims from Supabase, and the dashboard shows them (checked with a Playwright script: the MCP server's browser was locked by another session)
- [x] A second `npm run seed` resets the queue, and `uv run -m backend.seed` without `.env` still seeds SQLite
- [x] The backend's pool holds at most 4 connections: after 80 requests at once, `pg_stat_activity` showed 4 idle Supavisor connections for the backend, one for the check and Supabase's own `pg_net` worker, which also counts as user postgres. So the agent's processes get pools of 2, not 4: at most 4 + 2 + 2 = 8, plus `pg_net`
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 3: The backend's rules for sign-off and repeats

**Builds:**
- `thread_id` on the claim, set by `start_claim`
- `sign_off_claim` recording the handler and the time, moving the claim to `in_progress` and no longer paying
- `pay_claim` paying over the limit only after a sign-off, and recording the sign-off on the payment
- Repeats of a decision or a payment counted as done
- After a sign-off is committed, a background post to the agent's service at `UNDERCOVER_AGENT`
- `ClaimDetail` showing the thread and the sign-off

**Why now:** these are the rules that keep money safe while the agent pauses and restarts. As with the sign-off rule in the pilot, they belong in the backend and are clearest tested straight through the API, before any graph relies on them.

- [x] `POST /api/claims/{id}/start` with a thread id saves it, and `GET` returns it
- [x] Tests of sign-off: a claim `awaiting_sign_off` signed off by a handler who can approve over the limit becomes `in_progress` with the handler and time recorded and no payment; an unknown handler, a handler who can't, and a claim in any other state are refused as today
- [x] Tests of payment: over the limit with no sign-off is refused (403); after a sign-off the approved payout is paid and the payment shows who signed off and when; an amount different from the approval is refused
- [x] Tests of repeats: the same decision twice returns the claim with one decision, even once it's decided; a different decision is refused (409); the same payment twice returns the claim with one payment; a different amount is refused
- [x] A test shows a sign-off posts the claim id to the agent's service once it's saved, and that a sign-off still stands when the service can't be reached. The session dependency has `scope="function"`, so the transaction commits before the response and the background task; the test reads the claim from inside the stand-in for the service and finds it already `in_progress`
- [x] The route rules test still passes
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 4: The claim agent as a graph

**Builds:**
- `agent/tools.py`: the claim agent's tools, moved out of `agent/main.py` so the graph and the entry points can both use them without a circular import
- `agent/graph.py`: the claim's state (its messages, the claim id, the model calls, and where the claim stands), the five nodes, the two conditional edges and `build_graph(model, checkpointer)`
- The checkpointer: `PostgresSaver` on a pool of at most 2 connections in the `undercover` schema, set up on first use
- `run(claim_id, thread_id)`: starts the claim and streams the graph with `durability="sync"`, posting each step
- `pay_claim` removed from the claim agent's tools
- The claim instructions changed to match: record the decision and finish with one line; the system pays an approval, after a handler's sign-off when it's over the limit

**Why now:** the backend's rules are in place, so the graph can lean on them. This phase gets one claim from start to payment, or to the pause, on a stub model. Carrying on after a restart builds on it next.

- [x] A test on a stub model: a claim under the limit is decided and paid by the `pay` node, with every step on the claim and no `pay_claim` tool
- [x] A test: an approval over the limit stops at `sign_off`, the claim is `awaiting_sign_off`, no payment is made, and the thread's state shows `next` as `sign_off` with everything the agent worked out
- [x] A test: resuming that thread after a sign-off pays the claim once, with the handler and the time on the payment, and resuming it a second time changes nothing
- [x] A test: a handler who signed off before the graph reached `sign_off` is found there, and the claim is paid without a pause
- [x] Tests: a decline and a referral end with no payment; a refusal from `record_decision` goes back to the model, which corrects it; a model that errors once is retried; a model that never stops is cut off after 30 calls and the claim is released
- [x] `get_graph().draw_mermaid()` shows the five nodes and the edges above
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 5: Carrying on after a restart, the agent's service and the dashboard

**Builds:**
- `carry_on(claim_id)`, and the start of every `uv run -m agent` carrying on each claim left `in_progress` and finishing a stopped queue run
- `agent/service.py` with `resume_claim`, started by `npm run dev` on port 8002
- On the dashboard:
  - the sign-off button reads "Sign off $3,750.00"
  - a claim signed off but not yet paid shows "Signed off by Dana Whitfield. Waiting for the agent to pay it." and shows as in progress
- An end-to-end stand-in for the agent's service on port 8003 (`e2e/agent-stand-in.ts`, run by Node directly, so `tsc` and ESLint check it with the other e2e files), which records what it's sent

**Why now:** this is the brief's main change. With the graph and its checkpoints in place, carrying on is a matter of finding the thread and choosing how to start it again. The service is how a sign-off reaches the agent.

- [x] A test of a stop partway: a stub model that raises `KeyboardInterrupt` after the claim's first steps (which `work_one` doesn't catch, as with Ctrl-C) leaves the claim `in_progress`; the next run carries it on with the same thread, the attempts unchanged and one decision
- [x] A test: a claim that fails with an error is released as today and started again on a new thread from a clean start
- [x] A test: a claim signed off while no agent was running is paid by the next `uv run -m agent`, before any new claim is started
- [x] A test: a queue run with no finish time is finished, with a note, by the next run
- [x] Tests of the service on a stub model: `resume_claim` on a claim paused at sign-off returns at once and the claim is paid; on a claim not yet paused it does nothing
- [x] vitest tests for the sign-off button and the signed-off-but-unpaid note
- [x] A Playwright test: a claim set up through the API as an approval over the limit, signed off on the dashboard, shows as in progress with the sign-off, and the stand-in on port 8003 received that claim id; the test never reaches port 8002
- [x] `npm run dev` starts the backend, the agent's service and the dashboard, and `curl http://127.0.0.1:8002/health` answers
- [x] `npm run check` is green with `.env` moved out of the way

## Phase 6: A live run, and handover

**Builds:** no new features. A live run on Supabase and the real model, capped at five claims, with fixes for anything it turns up, and the documents brought up to date.

**Why:** the tests run on SQLite, an in-memory saver and stub models. This is the first time the graph, the checkpointer on Supabase, the service and the dashboard work together for real. The cap keeps it to a few cents.

- [x] After `npm run seed`, with `npm run dev` running, `uv run -m agent --cap 5` on DeepSeek V4.1 Flash works five claims, and a claim over the limit (CLM-1003 last time) waits for sign-off
- [x] Signed off on the dashboard through the Playwright MCP server, that claim shows as decided and paid within five seconds, with the handler and the time
- [x] After a reseed, a run killed with Ctrl-C after a claim's first steps carries on with the same thread on the next `uv run -m agent`, with the attempts unchanged and one decision; the claim's thread id and its checkpoints are checked through the Supabase MCP server
- [x] During the live run, `SELECT count(*) FROM pg_stat_activity WHERE usename = 'postgres'` through the Supabase MCP server never shows more than 12
- [x] Through Langfuse's API, the held claim's session has traces from before and after the sign-off
- [x] No claim was decided or paid twice, and none is left `in_progress`
- [x] Updates to the documents:
  - `docs/SPEC.md`: its section on working the queue says the agent waits for a sign-off and carries on after one or after a restart, and its Rules are unchanged
  - `docs/TECH_STACK.md`: describes the graph, Supabase with SQLAlchemy Core, the checkpointer, the agent's service and Langfuse
  - `docs/PROCESS.md`: says `npm run dev` starts three parts and `npm run seed` seeds Supabase
  - `docs/STATUS.md`: describes the product as it now is, with every command
- [x] `npm run check` is green, and the walkthrough of each phase, its key files and its main design choices is in the final report

**Results, December 13, 2026:**
- The capped run worked CLM-1001 (approved, paid $420), CLM-1008 ($2,240) and CLM-1011 ($1,150), both approved and held for sign-off, CLM-1018 (referred) and CLM-1010 (declined).
- The first sign-off took 9.5 seconds to show as paid. To bring it under five seconds:
  - the claim page reads in 3 queries
  - reads use no transaction
  - the pool's pre-ping became a recycle every 5 minutes
  - the backend writes the sign-off step
  - the service resumes after a single read
  - the service opens its checkpointer at startup

  After a reseed, CLM-1003 ($3,750) showed as paid 4.7 seconds after Dana Whitfield's sign-off.
- The Playwright MCP server's browser was held by another session, so the dashboard was driven by a Playwright script in Node instead, clicking the same button.
- The Supabase MCP server wasn't authenticated, so the thread, the checkpoints and the connection count were checked with read-only queries over the app's own connection.
  - The Ctrl-C run kept thread `CLM-1001-2c745d76` with 19 checkpoints and attempts 0.
  - `pg_stat_activity` for the postgres user peaked at 9, sampled every two seconds. That includes `pg_net` and the sampler's own connection.
  - Once the Supabase MCP server was authenticated, the checks were redone through it, read-only, after a further reseed and run.
    - CLM-1001 was on thread `CLM-1001-bcad2c19` with 15 checkpoints, attempts 0, one decision and one payment.
    - CLM-1003 was on `CLM-1003-121dd9d2` with 20 checkpoints, signed off by Marcus Oyelaran and paid once.
    - No claim had been decided or paid twice, and none was left `in_progress`.
  - Supabase's advisor flags Row Level Security as off on the `undercover` tables. The `anon` and `authenticated` roles have no privileges on any `undercover` table, and the app connects as `postgres`, so it was left for the security build.
- Langfuse Cloud has retired its v3 traces API, so the sessions were read through the v2 observations API. Session `CLM-1003-4e15d256` has a trace at 20:52:02, before the sign-off at 20:52:35, and one at 20:52:37, after it.
- No claim had two decisions or two payments, and none was left `in_progress`.

## Before implementing

- `DATABASE_URL` (the session pooler string from the lab) and the Langfuse keys are in `.env`.
- The Supabase MCP server is added for Claude Code, read-only and limited to our project, and authenticated with `/mcp`.

## Not in this build

As the brief says, a handler can only sign off. Rejecting a held payout comes later. The rules in `docs/SPEC.md` stay as they are, and the queue agent stays on `create_agent`. A handler deciding a claim left for them, and scoring decisions against `data/evals/`, are for later builds.
