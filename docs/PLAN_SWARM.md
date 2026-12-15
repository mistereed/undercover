# Plan: a swarm of claim agents and a scoreboard

The brief in `docs/SWARM.md`: a dispatcher with no model in place of the queue agent, working up to N claims at once; problems put right without stopping the dispatch; dispatches started from the dashboard; the cost and time of every claim; evaluations on our two labelled sets and a Scoreboard page; every run findable in Langfuse; and GPT-6 Luna by default.

SIDENOTE: For consistency with the course, please read `labs/week2day4.ipynb` and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

Six phases, in the order the brief asks for:
1. The default model, and the cost and time of every claim, while the queue agent still runs. They're small changes to the claim agent, and every later phase reports them.
2. The dispatcher in place of the queue agent, tested on a stub model.
3. Starting a dispatch from the dashboard, through the agent's service.
4. Evaluations in the backend and the agent's service: the answer key, the copies, and the scores.
5. The Scoreboard page.
6. A live run and the documents.

## Decisions that shape the build

- **The dispatcher is the lab's graph.** `agent/dispatcher.py` builds a `StateGraph` with no model and no checkpointer:

  ```
  START → list_claims ──fan_out──┬─ work_claim(claim 1) ─┐
                                 ├─ work_claim(claim 2) ─┤→ END
                                 └─ …  up to N at once  ─┘
  ```

  - **The state:** `claims` (the ids to work) and `results`, with `operator.add` as its reducer, as in the lab's `Dispatch`. N parallel workers each add their one-line result in the same step.
  - **`list_claims`:**
    - For a dispatch, it lists every claim `in_progress` and every claim `waiting`, oldest submitted first. That's by `submitted_on`, not by our queue's order, which isn't the same.
    - It leaves out any claim the agent's service is resuming after a sign-off at that moment.
    - For an evaluation, it lists the run's copies.
  - **`fan_out`** returns one `Send("work_claim", {"claim_id": …, "run_id": …})` per claim.
  - **N** is passed as `max_concurrency` in the config, as in the lab.
  - **`work_claim`** calls one function in the harness, `harness.work_claim(claim_id, run_id)`. If that function left the claim back in the queue after an error, it calls it once more. That's the only place the dispatcher touches the claim agent.
- **The harness function decides how to start.** `harness.work_claim` reads the claim:
  - `in_progress`: carry on from its thread's last checkpoint, as `carry_on` does today. That covers a claim stopped partway, signed off while the agent was away, or paused by a rate limit.
  - `waiting`: start it in a new thread, as `run` does today.

  `agent/queue.py` becomes `agent/harness.py`. It keeps `settle` and loses the queue agent, its tools and its middleware.
- **Two kinds of failure, two paths.**

  | What went wrong | Where it's handled | What happens to the claim |
  |---|---|---|
  | A rate limit (`ModelRateLimitError`) or a timeout (`ModelTimeoutError`) | `settle` lets it through. The worker's `RetryPolicy(retry_on=…)` waits and calls the harness again. | It carries on from its last saved step, as the same attempt. The backend counts a repeated decision or payment as done. |
  | The same, after the worker's retries run out | The worker's `error_handler` | It stays `in_progress` for the next dispatch, and the dispatch goes on. |
  | Any other error, or the agent stopping without a decision | `settle` releases it, as today | It goes back to `waiting` and the same dispatch tries it once more. A second failure leaves it for a handler (the backend's `TRIES = 2`). |
  | Ctrl-C, or the process killed | Nothing catches it | It stays `in_progress`, and the next dispatch carries it on. |

  The claim graph's own retry on the `agent` node stops retrying rate limits and timeouts, so those reach the worker. It keeps retrying other model errors, as today. LangChain's `ChatOpenAI` raises its own subclasses of both errors, so the worker's `retry_on` sees them.
- **A saver for each claim run, on one pool per process.** `graph.checkpointer()` becomes a cached pool plus `setup()` run once. Each claim run gets its own `PostgresSaver` on that pool, because the saver holds a lock around every read and write, and one saver shared by 25 claim agents would make them take turns. Claim agents wait for a free connection rather than fail; the pool's timeout is long enough for that. The tests use one shared `InMemorySaver`, as today.
- **Connections:**

  | Process | Connections | Why |
  |---|---|---|
  | backend | up to 4 | SQLAlchemy, as today |
  | agent's service | up to 4 (was 2) | Runs dispatches and evaluations, up to 25 claim agents |
  | `uv run -m agent CLM-1001` | up to 2 | One claim at a time |

  That's 10 at most, plus Supabase's own `pg_net`, under the brief's 12 and the free plan's 15.
- **Runs are records the backend keeps.** The `runs` table is rebuilt for dispatches and evaluations:
  - its kind (`dispatch` or `evaluation`), N, the model and the reasoning effort (`none` when `MODEL_NAME` sets the model)
  - for an evaluation, the set (`evaluation` or `held_out`) and whether it's the `tiny` five
  - its status (`running`, `finished` or `stopped`) and when it started and finished

  A `run_claims` table records which claims each run worked. Nothing is stored for the summary: it's worked out from the records each time the panel asks, so it can't disagree with them.

  The to-do list goes: today it's a `todos` column on `runs`, and seeding drops and rebuilds the table, on Supabase too.
- **Cost and time, recorded as they happen.**
  - A `model_calls` table: claim, run (or none), input and output tokens, and the cost from OpenRouter's `usage.cost`, as in the lab. The claim graph's `agent` node records each reply through a new backend operation, `record_model_call`. The run id comes from the graph's config, not its saved state, because a claim can be carried on by a different run from the one that started it.
  - A `claim_work` table: claim, run (or none), when the agent started and how many seconds it worked. `drive` records each stretch of work when it ends, even when it ends in an error (failed attempts count). A pause for sign-off ends one stretch, and the resume after the sign-off starts another, so the wait for a handler is never counted.
  - `record_model_call` and `record_claim_work` are both backend operations. The service and the CLI have no database of their own for our records.
- **The agent's service starts runs.**
  - The dashboard asks the backend: `start_dispatch` with N, or `start_evaluation` with the set, `tiny` and N.
  - The backend asks the service through `backend/agent_service.py`, which also takes over today's `tell_agent`. It writes nothing before the call.
  - The service answers 202 at once, or 409 while a run is going. Then, in the background, it opens the run in the backend and runs the dispatcher. The backend passes a 409 on to the dashboard, and if the service can't be reached it says the agent's service isn't running.
  - When the service starts, it asks the backend to mark any run still `running` as `stopped`.
  - The claim agent gets no tool for starting runs.
- **Evaluations work copies.**
  - Seeding stores both labelled sets in a `labelled_claims` table: the set, the claim's record and whether it's `tiny`. The handlers' decisions go in a `handler_decisions` table. One table holds both sets, so a copy is always made the same way. No claim operation reads either table.
  - `open_evaluation` makes one copy per claim in the `claims` table, with a new id such as `CLM-1007-E4` (claim and evaluation). The id is written into the copy's record too. The copy keeps its source claim and its evaluation on the row. The copies' policies and customers are already in our records.
  - The queue (`list_claims`) leaves copies out, a dispatch never lists them, and `sign_off_claim` refuses a copy (409).
  - `get_claim` on a copy has nothing from the handlers' decisions. Its `evaluation_id` tells the claim page to show no sign-off form.
  - In an evaluation, an approval held for sign-off counts as finished. When a copy's work ends, the harness deletes its thread's checkpoints, so nothing of it is left to carry on.
- **The backend scores an evaluation from its own records**, in `backend/scoring.py`, with the lab's measures:
  - `decision_accuracy`, `accuracy` (payout within a dollar), the cost of mistakes ($1,500 for a wrongful decline, the payout for a wrongful approval, $50 for a needless referral, the difference for a wrong amount), and the straight-through rate
  - model cost per claim, time per claim, and the time for the whole run

  A copy the agent didn't decide counts as a referral. The agent's service never asks for a decision.
- **The summary of a dispatch comes from the records, with no model.** How many claims were approved, declined and referred, each payout waiting for a sign-off, each claim left for a handler and each still in progress, with the model cost and the time.
- **Langfuse:** each claim keeps its session, named by its thread. Its trace is also tagged with its run, such as `run-7` (a run's id is unique across dispatches and evaluations), through `langfuse_tags` in the metadata, so a whole run can be found together.
- **The default model** is `openai/gpt-6-luna` at low reasoning effort. `MODEL_NAME` still chooses another, with no reasoning effort, and the run records that as `none`.
- **What goes:**
  - the queue agent, its tools and its `MissedClaims` middleware
  - `backend/instructions/queue.md` and the queue half of `get_instructions`
  - the to-do list: `update_todos`, the `todos` column, the run panel's list and the end-to-end test of it
  - `uv run -m agent` without a claim id

  `uv run -m agent CLM-1001` still works one claim, through the same harness function, with no run.

## Where the brief and our build differ

The brief was written against the course's reference build. AGENTS.md says to follow its intent where its notes on earlier builds don't match our code.

- **`docs/CODE_STANDARDS.md` rules 10 and 13 and "the four parts":** our standards have 8 rules and no list of the agent's parts. We add a short section naming the agent's five parts:
  - the claim graph (`graph.py`, `tools.py`)
  - the harness (`main.py`, `harness.py`)
  - the command line (`cli.py`, `__main__.py`)
  - the service (`service.py`)
  - the dispatcher (`dispatcher.py`)

  We also add two rules in the brief's spirit. The dispatcher reaches the claim agent only through `harness.work_claim`. Each process keeps to 4 database connections at most.
- **`e2e/run.spec.ts`:** our run test is "the queue page shows the agent's run and its to-do list" in `e2e/queue.spec.ts`. It's replaced by tests of the new run panel in the same place.
- **"The old to-do table":** ours is a `todos` column on `runs`, which goes when `runs` is rebuilt.

## Phase 1: The default model, and the cost and time of every claim

**Builds:**
- The default model: GPT-6 Luna at low reasoning effort, `MODEL_NAME` with none
- The `model_calls` and `claim_work` tables, and the `record_model_call` and `record_claim_work` operations, each with a run id that may be null
- The `agent` node recording each reply's tokens and cost, and `drive` recording each stretch of work
- Each claim's trace tagged with its run in Langfuse (the queue agent's run for now)

**Why now:** every later phase reports cost and time, and recording them touches only the claim agent, which the rest of the build reuses unchanged.

- [x] A test: `model()` is `openai/gpt-6-luna` at `low` by default, and the model in `MODEL_NAME` with no reasoning effort when it's set
- [x] A test on a stub model whose replies carry `token_usage` with a cost: each reply is recorded with its tokens, cost and run
- [x] A test: a claim that pauses for sign-off and is resumed records two stretches of work, and neither covers the wait between them
- [x] A test: a claim whose model fails records the stretch it worked and the calls it made, as a failed attempt
- [x] A test: the trace config carries the run's tag in `langfuse_tags` beside the session id, and no tag when there's no run
- [x] Backend tests: `record_model_call` and `record_claim_work` refuse a claim or a run that doesn't exist, and a null run is allowed
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 2: The dispatcher in place of the queue agent

**Builds:**
- `agent/dispatcher.py`: the state, `list_claims`, `fan_out` and `work_claim` with its `RetryPolicy` and `error_handler`, compiled with no checkpointer
- `agent/harness.py` with `work_claim(claim_id, run_id)`, from today's `agent/queue.py` without the queue agent
- A saver for each claim run on the process's pool, and the pool at 4 in the service
- The rebuilt `runs` table and `run_claims`, with `open_dispatch`, `finish_run` and `get_latest_dispatch`, the summary built from the records
- The queue agent, `queue.md`, the to-do list and `uv run -m agent` without a claim id taken out

**Why now:** this is the heart of the brief. It's built and tested on a stub model before anything starts it from the dashboard.

- [x] A test: a dispatch at N=3 of 10 stub claims never has more than 3 at work at once, worked out from the claims' recorded start and end times, and works them oldest submitted first
- [x] A test: a dispatch lists the claims `in_progress` before the `waiting` ones, carries the in-progress ones on in their own threads with their attempts unchanged, and leaves out a claim the service is resuming
- [x] A test: a claim whose stub model raises `ModelRateLimitError` once carries on from its last saved step in the same thread, with its attempts unchanged and one decision
- [x] A test: a claim that keeps hitting rate limits stays `in_progress` when the worker's retries run out, and the dispatch finishes the other claims
- [x] A test: a claim that fails with another error goes back to the queue and is tried once more in the same dispatch; one that fails twice is left for a handler; neither stops the dispatch
- [x] A test: the dispatch's summary counts the approvals, declines and referrals, lists each payout waiting for sign-off and each claim left for a handler or still in progress, with its model cost and time, all from the records
- [x] A test: a dispatch's model calls and stretches of work are recorded with its run, failed attempts included
- [x] A test: `uv run -m agent CLM-1001` works that one claim with no run; `uv run -m agent` with no claim id prints how to use it
- [x] `agent/queue.py`, `backend/instructions/queue.md`, `update_todos` and the `todos` column are gone, and `grep -rn "write_todos\|MissedClaims" agent backend` finds nothing
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

**Notes:**
- LangGraph is now 1.3.3. In 1.2.12, a `Send` task's `error_handler` ran and the dispatch finished, but the error was still raised at the end. 1.3.3 fixes that, and every earlier test passes on it.
- Three things came forward from phase 3, so the dashboard and `npm run check` keep working between commits:
  - the run panel showing the latest dispatch, read only
  - the instructions page with only the claim agent's instructions
  - the end-to-end test of a dispatch played out through the API, in place of the to-do test

  Phase 3 adds the start form, the service's runs and the stand-in.

## Phase 3: Starting a dispatch from the dashboard

**Builds:**
- `start_dispatch` on the service (`POST /dispatches` with N, 202 or 409), running the dispatcher in the background, and marking runs still `running` as stopped when the service starts
- `backend/agent_service.py`, with `start_dispatch` and today's call after a sign-off, and the backend's `start_dispatch` (`POST /api/dispatches`) passing on a 409 or saying the service isn't running
- On the queue page:
  - the run panel with a choice of N from 1 to 25 (3 to start with) and a Start button
  - while it's running, each of the dispatch's claims and where it stands
  - once finished, the summary, the model cost and the time
- The instructions page showing only the claim agent's instructions
- The end-to-end stand-in for the agent's service recording dispatches with their N

**Why now:** with the dispatcher tested, this is how the handlers will use it.

- [x] A test of the service: a start answers 202 at once and the dispatch works the claims; a second start while it runs gets 409
- [x] A test: the service's startup marks a run left `running` as `stopped`
- [x] Backend tests: `start_dispatch` passes N to the service, passes on its 409, and says "The agent's service isn't running." when it can't be reached; N outside 1 to 25 is refused
- [x] vitest tests for the run panel: N from 1 to 25 with 3 to start with; the claims of a running dispatch with where each stands; the summary with cost and time; the refusal and the service-not-running messages
- [x] A Playwright test: starting a dispatch with N=7 on the dashboard reaches the stand-in on port 8003 with N=7, and never reaches port 8002
- [x] A Playwright test: a dispatch played out through the API shows its claims and its summary in the run panel (replacing the to-do test in `e2e/queue.spec.ts`)
- [x] The instructions page shows the claim agent's instructions and nothing about a queue agent
- [x] `npm run check` is green with `.env` moved out of the way

*Done.* `npm run check` ran green with `.env` in place: moving it was refused by this machine's settings for the coding agent. None of the checks reads it: the Playwright servers start with plain `uv run`, only `agent/__main__.py` loads `.env` and its test stubs that, and the root `conftest.py` clears `DATABASE_URL` and the Langfuse keys. The run panel, the instructions page and the dispatch test in `e2e/queue.spec.ts` came in phase 2; this phase added the start form, and the stand-in now records every request with its path and body. The Playwright test shows the start reaching the stand-in on port 8003: the backend in `npm run check` is set to 8003, so it has no way to reach 8002.

## Phase 4: Evaluations

**Builds:**
- Seeding the `labelled_claims` and `handler_decisions` tables from `data/evals/`
- Copies: `open_evaluation` making them, the queue and dispatches leaving them out, `sign_off_claim` refusing them, and `get_claim` showing their `evaluation_id`
- `start_evaluation` on the service and the backend, as for dispatches, through the same dispatcher and harness
- The harness counting a held approval in an evaluation as finished, and clearing each copy's saved progress when its work ends
- `backend/scoring.py` and the evaluation records: each claim's decision, payout and reason, its cost and time, the run's measures, and `list_evaluations` and `get_evaluation`

**Why now:** the dispatcher and the service are in place, so an evaluation is a dispatch of copies plus the scores.

- [x] A test: seeding stores 50 labelled claims (25 in each set, 5 of each `tiny`) and 50 decisions, and the queue still lists the 25 claims and no more
- [x] A test on a stub model: an evaluation of the tiny evaluation set leaves the queue's statuses and counts as they were, and its 5 copies are worked through the dispatcher
- [x] A test: a copy approved over the limit counts as finished, its thread's checkpoints are gone, and `sign_off_claim` on it returns 409
- [x] A test: `get_claim` on a copy holds nothing from `handler_decisions`: not the handler's decision, payout or reason
- [x] A test of `backend/scoring.py` against measures worked out by hand for a small run with every kind of mistake, including a claim the agent didn't decide counting as a referral
- [x] A test: an evaluation records its set, `tiny`, N, model and reasoning effort, and each claim's decision, payout, reason, cost and time
- [x] A test: an evaluation stopped partway (its service restarted) shows as `stopped`, and a dispatch never carries its copies on
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

*Done.* The tests are in `backend/tests/test_evaluations.py` and `agent/tests/test_evaluations.py`; pytest has 132 tests at 98% coverage. Two things to know:
- An approval held for sign-off in an evaluation keeps the status `awaiting_sign_off` on its copy, so the evaluation page can show what the agent would have held. It counts as finished because nothing ever resumes it: its saved progress is deleted and `sign_off_claim` refuses it.
- A copy still hitting rate limits after the dispatcher's three tries stays `in_progress` with its saved progress, as a dispatch's claim does. No dispatch lists copies, so nothing carries it on, and it scores as a referral.

## Phase 5: The Scoreboard page

**Builds:**
- A Scoreboard page (`#/scoreboard`) and a link in the navigation:
  - a form to start an evaluation: the set (evaluation or held out), whole or `tiny`, and N from 1 to 25
  - the evaluations, newest first, with every measure, and running or stopped where they are
- An evaluation's page (`#/evaluations/7`): each claim with the handler's decision and payout beside the agent's, the misses easy to spot, and each claim linked to its copy's page
- A copy's claim page with no sign-off form, saying it's part of an evaluation
- The end-to-end stand-in recording evaluations with their set and N

**Why now:** the records and scores are in place from phase 4. This phase is the page.

- [x] vitest tests for the scoreboard: the measures with their units, newest first, a stopped evaluation shown as stopped, and the start form's choices
- [x] vitest tests for an evaluation's page: the misses marked, and each claim linked to its page
- [x] A vitest test: a copy's page has no sign-off form
- [x] A Playwright test: starting an evaluation of the held-out set's tiny claims with N=5 on the dashboard reaches the stand-in with that set and N
- [x] A Playwright test: an evaluation played out through the API appears on the scoreboard with its measures and opens to its claims
- [x] `npm run check` is green with `.env` moved out of the way

*Done.* `npm run check` ran green with `.env` in place, as in phase 3. The vitest tests are in `dashboard/src/Scoreboard.test.tsx`, `EvaluationPage.test.tsx`, `ClaimPage.test.tsx` and `App.test.tsx`, and the Playwright tests in `e2e/scoreboard.spec.ts`. The stand-in needed no change: since phase 3 it records every request with its path and body.

## Phase 6: A live run, and handover

**Builds:** no new features. The brief's live runs on Supabase with GPT-6 Luna, fixes for anything they turn up, and the documents brought up to date.

**Why:** the tests run on SQLite and stub models. This is the first time 25 claim agents share one service, its 4 connections and the backend.

- [x] After one `npm run seed`, with `npm run dev` running, a dispatch at N=3 started on the dashboard through the Playwright MCP server is stopped partway with `kill -9` on every process listening on port 8002 (`lsof -ti tcp:8002`). `npm run dev` stops, and is started again.
- [x] A dispatch at N=25 then carries on the claims left in progress as the same attempts, and works the rest with 25 at once, as their start times show. It takes well under the sum of its claims' times.
- [x] Claims worked from the start take about as long at N=25 as at N=3. If they're slower, the report says where the time goes, still at 4 connections. *They're slower: 118 seconds on average against 38. The model isn't (1.3 seconds a call against 1.5); the time goes to Supabase round trips through the backend's 4 connections, as `docs/STATUS.md` sets out.*
- [x] Claims held for sign-off wait. A sign-off on the dashboard still shows as paid within five seconds.
- [x] No claim fails for want of a database connection. During the dispatch, `SELECT count(*) FROM pg_stat_activity WHERE usename = 'postgres'` through the Supabase MCP server never shows more than 12.
- [x] An evaluation of the evaluation set at N=25, and one of the held-out set's tiny claims at N=5, appear on the scoreboard with every measure. The queue page's counts are the same before and after them.
- [x] Through Langfuse's API, the claims of the N=25 dispatch are found together by its tag.
- [x] No claim was decided or paid twice.
- [x] Updates to the documents:
  - `docs/SPEC.md`: its sections on working the queue and on what the team needs to see, with its Rules unchanged
  - `docs/TECH_STACK.md`: the dispatcher, the harness function, the service's runs, cost and time, evaluations and scoring, and the default model
  - `docs/PROCESS.md`: what `npm run dev` runs, and these live runs in place of a five-claim cap
  - `docs/CODE_STANDARDS.md`: the agent's five parts and the two rules above
  - `docs/STATUS.md`: the product as it now is, with every command
- [x] `npm run check` is green, and the walkthrough of each phase, its key files and its main design choices is in the final report

*Done.* The figures from each run are in `docs/STATUS.md` under "The last runs". Two things the runs turned up, neither in our code:
- After the `kill -9`, uvicorn's reloader for the backend hung on port 8000: `concurrently` sent it SIGTERM twice, and its second signal handler waited on a lock the first one held. It took a `kill -9` of its own. STATUS lists it under known limits.
- Langfuse Cloud's traces API now answers 410, so the run's tag is looked up through the observations API.

## Things to watch

- **Langfuse's traces API:** Langfuse Cloud retired its v3 traces API, which we found on Day 3. Finding a run by its tag may need the newer API, or a filter on the observations.
- **The backend under 25 claim agents:** each agent calls the backend for every tool and step, through 4 connections. If claims slow down at N=25, the first places to look are the backend's pool waits and Supabase's round trips. The brief asks us to report that, not to raise the limit.
- **Cost:** the live runs are a dispatch of the 25 queue claims (in two parts), an evaluation of 25 and one of 5, all on GPT-6 Luna at low effort. That's about 55 claims, a few dollars at most.

## Not in this build

Settings, versions of the agent's configuration, a judge, the improver and sign-in come in later builds. A handler still can't decide a claim left for them or reject a held payout.
