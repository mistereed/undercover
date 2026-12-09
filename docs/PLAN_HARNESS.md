# Plan: the agent's harness

The brief in `docs/HARNESS.md`: one run works the whole queue, with a to-do list the team can watch, a fresh helper for each claim, the claims manual looked up section by section, problems put right automatically, DeepSeek V4.1 Flash by default, and instructions the team can read.

Five phases. The backend comes first because the agent and the dashboard both build on its new operations, and the rules that keep claims safe (no claim decided or paid twice, a claim that fails twice left for a handler) belong there, as the sign-off rule did in the pilot. Then the agent that works one claim, then the agent that runs the queue on top of it, then the dashboard, then a live run.

## Decisions that shape the build

- **Two agents, both built with LangChain's `create_agent`.** The *queue agent* runs the queue: it reads the waiting claims, plans a to-do list, hands each claim to a *claim agent* and writes the summary. The claim agent works one claim from a clean start, as the pilot's agent did, and reports back in one line. The hand-off is a tool, `work_claim`, that starts a new claim agent with a fresh message history each time. So the queue agent's conversation grows by one line per claim, not by every document the claim agent read, and each claim's work stays focused. No new framework: the brief asks for our own agent, and LangChain already gives us the agent loop and the middleware we need.
- **The claim agent's steps are still recorded on its claim.** The claim agent posts its steps exactly as the pilot's agent does. The queue agent's own work shows as the to-do list and the summary on the queue page.
- **Sections, not whole documents.** Two new tools replace `get_policy_wording`: `list_sections(document)` lists the numbered sections of `policy_wording` or `claims_manual`, and `read_section(document, section)` returns one section. The agent reads the list, then only the sections it needs. Each call is a step on the claim, so the claim page shows exactly which sections it read, such as `read_section claims_manual 9` and the start of "9. Repeat claims".
- **The backend owns the safety rules; the agent's code owns the run.**
  - A new operation, `release_claim`, is how a failure gets recorded. It puts an undecided claim back in the queue (`waiting`) and counts the attempt. On the second failure the claim moves to a new state, `needs_handler`, shown as "Left for a handler". A claim whose approval is recorded but whose payment failed goes to `awaiting_sign_off`, where a handler can check it and pay it through the existing sign-off panel. The backend already refuses a second decision and a second payment, so a retry can never decide or pay a claim twice.
  - `work_claim` catches any failure of the claim agent (a timeout, a provider error, a step that fails, a claim agent that loops past its limit), releases the claim and returns one line saying what happened. One bad claim never stops the run.
- **Middleware from LangChain does the routine resilience.** `ModelRetryMiddleware` retries a model call that times out or errors, on both agents. `ModelCallLimitMiddleware` stops a claim agent that goes round in circles, which then counts as a failure. Our own small middleware does the check for missed claims: when the queue agent tries to finish, it asks the backend whether any claim is still waiting within the run's cap (including claims put back for a retry). If so, it tells the agent which ones and sends it back to work, at most twice.
- **A run is a record in the backend.** `POST /api/runs` starts a run with its cap, `PUT /api/runs/{run_id}/todos` replaces its to-do list, `POST /api/runs/{run_id}/finish` stores the summary, and `GET /api/runs/latest` returns the current run for the dashboard. Each to-do item has a line of text and a status: `to_do`, `in_progress`, `done` or `left_for_handler`. The agent writes the whole list each time it changes, which is simpler than editing items one by one and is how LangChain's own to-do tool works. We write our own `write_todos` tool, because LangChain's keeps the list inside the agent where the dashboard can't see it, and has no "left for a handler".
- **The cap lives in the agent's code.** `work_claim` refuses to start a new claim once the run has started as many claims as its cap. A retry of a claim already started doesn't count again. Claims beyond the cap stay `waiting`.
- **Two sets of instructions.** `backend/instructions/queue.md` (running the queue) and `backend/instructions/claim.md` (working a claim), written from the policy wording and the claims manual. `GET /api/instructions` returns both, and the instructions page shows both. Nothing is written from `data/evals/`.
- **The model.** `deepseek/deepseek-v4.1-flash` at low reasoning effort by default, for both agents. `MODEL_NAME` still overrides it.
- **The command line.**
  - `uv run -m agent` starts one queue run on every waiting claim.
  - `uv run -m agent --cap 5` caps the run at five claims.
  - `uv run -m agent CLM-1001` works one named claim with a claim agent directly.

  The run prints a line per claim as `work_claim` reports it, and the summary at the end.
- **Not built here: recovery from a crash.** If the whole process stops (Ctrl-C, or the laptop sleeps), the claim being worked stays `in_progress` until the next seed, as in the pilot. Surviving a crash is durable state, which comes on Week 2 Day 3.

## Phase 1: The backend for runs, sections and failures

**Builds:**
- The `runs` table, with each run's cap, to-do list, summary and start and finish times
- An `attempts` count on each claim, and the `needs_handler` state
- The operations `start_run`, `update_todos`, `finish_run`, `get_latest_run`, `list_sections`, `read_section` and `release_claim`
- `GET /api/instructions` returning both sets of instructions, with first drafts of the two files

**Why first:** the two agents and the dashboard are built against these operations, and the failure rules are tested here directly, without any agent in the way.

- [x] `GET /api/documents/claims_manual/sections` lists the manual's 14 sections with number and title, and `GET /api/documents/policy_wording/sections` lists the wording's 12
- [x] `GET /api/documents/claims_manual/sections/9` returns the text of "9. Repeat claims", and an unknown document or section returns 404
- [x] `POST /api/runs` with a cap returns a new run; `PUT /api/runs/{run_id}/todos` replaces its to-do list; `GET /api/runs/latest` returns the newest run with its list; `POST /api/runs/{run_id}/finish` stores the summary and finish time
- [x] Tests on `release_claim`: an undecided claim in progress goes back to `waiting` with one attempt; released a second time it becomes `needs_handler`; an approval recorded but unpaid goes to `awaiting_sign_off`; a `waiting` or `decided` claim is refused (409). Each release adds a step with its reason
- [x] A test shows a released claim that is started again can't be given a second decision or a second payment
- [x] `GET /api/instructions` returns the queue and claim instructions, and `grep -rn "evals" backend/instructions` finds nothing
- [x] The existing test still passes for every route: an `operation_id`, a one-line docstring and no optional inputs
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 2: The claim agent

**Builds:** the claim agent: the pilot's agent with `list_sections` and `read_section` in place of `get_policy_wording`, DeepSeek V4.1 Flash by default, `ModelRetryMiddleware` and `ModelCallLimitMiddleware`. Also the claim instructions in full: read the claim, policy and customer, find the sections of the wording and the manual that apply (the manual's working steps, documents, payout rules, interpretation notes, conflicts, repeat claims and meals without receipts), decide, record and pay. `uv run -m agent CLM-1001` now uses it.

**Why now:** the queue agent hands every claim to this agent, so it has to work on its own first. It's the pilot's agent with better tools and a safety net, so it's a small, testable step.

- [x] The claim agent's tools are `get_claim`, `get_policy`, `get_customer`, `list_sections`, `read_section`, `record_decision` and `pay_claim`
- [x] Tests on a stub model: a claim read section by section is decided and paid, with the `read_section` calls among its steps; a model that errors once is retried and the claim still decided; a stub that never stops is cut off by the call limit
- [x] A test shows the default model is `deepseek/deepseek-v4.1-flash` at low reasoning effort and `MODEL_NAME` overrides it
- [x] With the backend running, after a reseed, `uv run -m agent CLM-1019` (a third claim in 12 months, which the manual covers) is decided on the real model, and its steps show `read_section claims_manual 9` (about a cent). Done December 9: referred in 22 seconds as a third claim in 12 months, "appears payable at $210", after reading wording sections 1, 3, 9 and 10 and manual sections 5, 6, 7, 9 and 10; the step reads `read_section {"document": "claims_manual", "section": 9}`
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 3: The queue agent

**Builds:** the queue agent with its tools: `list_waiting_claims` (the waiting claims, and how many more this run may start), `work_claim` (the hand-off to a fresh claim agent, with the cap, and the failure handling through `release_claim`) and `write_todos`. Plus the middleware for missed claims, the queue instructions, and the command line with `--cap`. The final message becomes the run's summary.

**Why now:** this is the brief's main change, from our code organizing the work to the agent organizing it. The pieces it relies on (the claim agent, the run record, the release rules) are already built and tested.

- [x] A test on stub models: a run writes a to-do list, works each claim through `work_claim`, ticks the items off, and the list and summary are stored on the run
- [x] A test of the cap: on a run capped at 2, a third `work_claim` is refused, and that claim stays `waiting`
- [x] A test: a claim agent that fails doesn't stop the run, and the next claim is still worked
- [x] A test: a claim that fails once goes back in the queue, the queue agent works it again, and it's decided
- [x] A test: a claim that fails twice is `needs_handler`, and its to-do item can be marked left for a handler
- [x] A test of the missed-claims check: a queue agent that tries to finish with a waiting claim within its cap is sent back, works it, then finishes; and with the cap reached it isn't sent back
- [x] A test of the command line: `--cap 5` starts a run capped at 5, no arguments caps it at the number of waiting claims, and a claim id works that claim
- [x] pytest passes with coverage at 80% or more, and ruff and pyright are clean

## Phase 4: The dashboard

**Builds:**
- **On the queue page:** a to-do list panel for the latest run, refreshing every two seconds, with each item's status and the run's summary once it's finished. "No runs yet" before the first.
- **The new state:** "Left for a handler" in Crimson, the brand's fifth color, on the queue and the claim page.
- **The instructions page:** both sets of instructions, under "Running the queue" and "Working a claim".

**Why now:** the agent's work is visible end to end through the API, so the pages can be built against real runs.

- [x] The queue page shows the latest run's to-do list with each item's status, and the summary when the run is finished
- [x] A claim in `needs_handler` shows "Left for a handler" in Crimson with white text, on the queue and on its page
- [x] The instructions page shows both sets of instructions, read only
- [x] vitest tests for the to-do panel (no run, a run in progress, a finished run) and the new state label
- [x] A Playwright test: a run and to-do list set up through the API (no model involved) show on the queue page, and a claim released twice shows "Left for a handler"
- [x] Checked in the browser in light and dark mode (with a Playwright script: the MCP server's browser was locked by another session): the to-do panel, the new label and the instructions page, following `docs/BRAND.md`
- [x] vitest passes with coverage at 80% or more, and ESLint, Prettier and tsc are clean

## Phase 5: A live run capped at five, and handover

**Builds:** no new features. A run on the real model capped at five claims, fixes for anything it turns up, and the documents brought up to date.

**Why:** the tests use stub models, so this is the first time the queue agent plans and hands off on a real one. The cap keeps it to a few cents.

- [x] After `uv run -m backend.seed`, `uv run -m agent --cap 5` works five claims on DeepSeek V4.1 Flash on its own, prints a line for each and a summary, and the other 20 claims stay `waiting` (a few cents). Done December 9: 5 approvals, $1,429.00 paid, CLM-1003 waiting for sign-off. The first run's summary counted the $3,750.00 waiting for sign-off as paid, so the queue instructions now say only payments made count, and a second run after a reseed got it right
- [x] Checked in the browser during that run (with a Playwright script, as the MCP server's browser was locked by another session), logging the to-do list every half second: the to-do list fills in and is ticked off, and a claim page shows its steps with the sections the agent read
- [x] No claim was decided or paid twice, and none is left `in_progress`
- [x] `docs/SPEC.md` brings the claims manual in from "Not for now", says decisions follow the wording and the manual, and adds the to-do list and "left for a handler"; `docs/TECH_STACK.md` describes the two agents, the middleware and the default model; `docs/STATUS.md` describes the product as it now is, with every command
- [x] `npm run check` is green, and the walkthrough of each phase, its key files and its main design choices is in the final report

## Not in this build

As the brief says: no other agent framework, and the rules in `docs/SPEC.md` stay as they are, including sign-off over $1,000. Recovering from a crash of the whole process, scoring the decisions against `data/evals/`, and any way for a handler to decide a claim left for them are for later builds.
