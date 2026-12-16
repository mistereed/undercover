# Plan: an improver for the claim agent, and handlers who sign in

The brief in `docs/IMPROVE.md`:
- Handlers sign in through Supabase Auth.
- The claim agent's configuration is kept in versions.
- A judge grades each explanation against the handler's reason.
- An improver agent runs rounds from the dashboard, with a handler approving every change.
- Each round has a spending limit.
- A Settings page holds the business's numbers.
- The whole dashboard looks like enterprise software.

SIDENOTE: For consistency with the course, please read `labs/week2day5.ipynb` and build the judge, the configuration's versions and the improver in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

Eight phases, in the order the brief asks for:
1. **Sign-in.** Every later page is built signed in.
2. **Settings, the approval limit as a setting, and the light and dark switch.**
3. **The configuration in versions, and the Configuration page.**
4. **The judge.**
5. **The improver.** The backend's records of rounds and recipes, `agent/improver.py`, and the agent's service running rounds.
6. **The Improvement page.**
7. **The look of the whole dashboard.**
8. **The live runs, the design review and the documents.**

This is more than the usual five or six phases. The improver alone would make one phase too large to check, so its backend work and its page are split, as are the look and the live runs.

## Before the live runs: Rodney's setup

Phase 8 needs the lab's last section, "Setting up for the product", to be done:
- the three handlers added in Supabase Auth, with sign-ups turned off
- `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` and `HANDLER_PASSWORD` in `.env`
- a credit limit on the OpenRouter key

Phases 1 to 7 don't need any of it. Their tests use stand-ins.

## Where the brief's notes don't match our build

The brief's notes come from Ed's build. Where ours differs, the plan follows each note's intent:

| The brief's note | Our build | What the plan does |
|---|---|---|
| `handler_decisions` holds the decision, payout and `tiny` only | It already holds the `reason` and the whole label as `record`, with its `reference` | Adds a `reference` column, filled in from the record at seeding, so the judge and the improver read it directly |
| The claim agent's client is `agent/api.py`, guarded by `test_the_agent_cant_read_the_scoreboard` | The client is `backend()` in `agent/tools.py`, and no test guards it | Adds that test, and puts the improver's calls in `agent/improver_api.py` |
| The one-run rule gives one message for every refusal | Ours is `BUSY` in `agent/service.py` | Each refusal names what is running |
| A run with no reasoning effort is recorded as `none` | Ours does the same | `default` from now on, because Luna also has a real level called `none` |
| `docs/CODE_STANDARDS.md` rules 7, 13 and 14 | Our standards have 10 rules, numbered differently | Adds rule 11 (the improver's client), rule 12 (the dashboard's Supabase client) and rule 13 (an agent's instructions are written as goals) |
| Claims take 12.4 s at N=3 and 21.4 s at N=25 | Ours take 38 s and 118 s (`docs/STATUS.md`) | No change. The improver's evaluations all run at the same N, 25 from the settings, so time per claim compares like with like. Phase 8 reports how much it moves. |

## Decisions that shape the build

### 1. Sign-in

```
Dashboard ── signInWithPassword ──▶ Supabase Auth ──▶ access token (a JWT signed with Supabase's private key)
Dashboard ── Authorization: Bearer <token> ──▶ backend
backend ── checks it with the public keys at <VITE_SUPABASE_URL>/auth/v1/.well-known/jwks.json
        ── finds the handler by the token's email ──▶ handlers.email
```

**In the backend:**
- `backend/auth.py` holds the whole check:
  - PyJWT's `PyJWKClient` and the audience `authenticated`, with Supabase's address read once from `VITE_SUPABASE_URL`.
  - Two FastAPI dependencies. `SignedIn` is any handler. `Senior` is a handler with `can_approve_over_limit`.
- **Missing or bad token:** 401. **Email that isn't a handler:** 403. **Not senior:** 403, saying why (for example, "Marcus Oyelaran can't approve the improver's proposals").
- **Which operations need it:** every action a handler takes.
  - `SignedIn`: `sign_off_claim`, `start_dispatch` and `start_evaluation`.
  - `Senior`: starting and stopping a round, approving or rejecting a proposal, and changing a setting.
  - `sign_off_claim` also refuses any handler who isn't senior.
- **Which stay open:** reads, and the service's own writes under `/api/runs`, until Week 3.
- **Sign-off:** it takes the signed-in handler, and its `handler_id` input goes.
- **Seeding:**
  - Stores each handler's `email`.
  - `data/handlers.json` sets `can_approve_over_limit` to `false` for Marcus Oyelaran and Priya Raman.

**In the dashboard:**
- `dashboard/src/auth.ts` is the only module that imports `@supabase/supabase-js`. It reads `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` and passes the session's access token to `api.ts`.
- **Without a session:** a sign-in page. There's no sign-up.
- **The header:** the handler's name and role, and **Sign out**.
- **`GET /api/me` (`get_signed_in_handler`):** tells the pages whether the handler is senior.

**The tests:**
- **pytest:** signs its own tokens with a test key and swaps the JWKS client for one that returns that key.
- **e2e:** a stand-in for Supabase Auth, `e2e/auth-stand-in.ts`. It:
  - signs tokens with an ES256 key of its own
  - serves `/auth/v1/token?grant_type=password`, `/auth/v1/user`, `/auth/v1/logout` and the public keys
  - answers the browser's cross-origin checks
  - accepts the three handlers' emails with one password

  Playwright points `VITE_SUPABASE_URL` at it for both the backend and the dashboard.
- **`.env`:** Vite reads it from the repo root for `npm run dev` only. `envDir` is off under Vitest and in the e2e dashboard, so `npm run check` never reads it.

### 2. Settings

- **The new file `data/improvement.json`:**
  - the objectives, the noise and the tolerance, with the lab's values
  - the spending limit for each round, $0.50 as in the lab
  - the claim agents at once in the improver's evaluations, 25
  - the models allowed

  The approval limit still comes from `data/company.json`.
- **Prices:** numbers in dollars per million input and output tokens:

  | Model | Reasoning efforts | $ in / $ out per million |
  |---|---|---|
  | `openai/gpt-6-luna` | none, low, medium | 0.10 / 0.50 |
  | `google/gemini-3.5-flash-lite` | minimal, low | 0.30 / 2.50 |
  | `deepseek/deepseek-v4.1-flash` | low | 0.30 / 1.20 |

- **With `MODEL_NAME` set:** the only model allowed is that model, at `default`, priced 0.
- **Storage:**
  - A `setting_changes` table keeps every version of the settings as one JSON record, with who changed it and when. The current settings are the newest row; seeding writes the first row with no handler.
  - Every part of the product reads them through `GET /api/settings`, and the agent's service reads them from there too.
  - The models allowed come from the file, so they can't be changed on the page.
- **A new approval limit applies to the decisions recorded after it:**
  - `record_decision` stores the limit in force on the claim, in a new `approval_limit` column.
  - `pay_claim` and `sign_off_claim` check against that stored limit.
  - `work_out_payout` uses the current one.
  - `backend/records.py` loses `PAYOUT_LIMIT`.
- **The appearance:** light, dark or the same as the computer. It's stored in the browser's `localStorage` and set as `data-theme` on the page. `styles.css` takes its colors from that attribute as well as from `prefers-color-scheme`.

### 3. The configuration in versions

- **A `configurations` table** holds each version's:
  - instructions, model and reasoning effort
  - what changed and the reason
  - who proposed it ("seeding", or "the improver in round 3") and who approved it, and when
  - the round that tried it
  - its state: `current`, `kept`, `rolled_back` or `under_test`

  Version 1 is seeded from `backend/instructions/claim.md` with `openai/gpt-6-luna` at `low`. Exactly one version is `current`.
- **A `recipes` table** holds each version of the improver's recipe, with its reason, the round and who approved it.
  - Version 1 is the lab's recipe, in `backend/instructions/recipe.md`.
  - A recipe has no verdict: an approved recipe is the one the next round follows.
- **Runs:** `runs` gains `config_version`. A dispatch and an evaluation started on the Scoreboard use the current version, and a round's evaluation uses the version under test.
- **How the service uses a version:**
  - It reads the run's version and builds that run's claim agents from it: model, effort and instructions.
  - The claim agent fetches its instructions with `get_agent_configuration` (`GET /api/configurations/{version}/agent`), which holds no scores. It replaces `get_instructions`.
  - The command line uses the current version.
- **A version's scores:** the averages of the whole-set evaluations that rounds ran on it. Only finished runs, never the tiny five, never one started on the Scoreboard. `backend/scoring.py` gains `grade` and the average over runs.
- **Diffs:** the backend works out every diff with `difflib`, as the lab does. It returns lines marked added, removed or the same, with a few lines of context, and the dashboard colors them. One diff component serves versions, recipes and proposals.
- **The Configuration page** (`#/configuration`) takes the place of the Instructions page. It shows:
  - the current version
  - every version, with its state and held-out scores
  - any version's change from the one before

### 4. The judge

- **`backend/judge.py` holds the one call to Jev.** It's `typesafe/jev-1.13` through `OpenRouter().alpha.decisions.create`, with the lab's rubric and three questions, and:
  - `server_url` read once from `OPENROUTER_URL`, which defaults to `https://openrouter.ai`
  - `timeout_ms=10_000`, with the SDK's retries off
- **What Jev sees:** the handler's decision, reason and reference beside the agent's decision, reason and section.
- **What we keep:**
  - **The score:** Jev's `score`.
  - **The letter:** the level with the highest probability, never the score rounded.
  - **The two checks:** stored as probabilities, shown as yes or no.
  - **The cost:** from the response.
- **When it grades:** `finish_run` grades an evaluation's claims in parallel, in a thread pool, before it marks the run finished.
  - **Within 20 seconds:** at most 10 seconds a call and up to 25 at once, so it finishes inside the agent's 30-second wait.
  - **An undecided claim:** F, without asking Jev.
  - **A failed call:** shows as not graded and is left out of the average.
  - **With `MODEL_NAME` set:** Jev isn't called and every claim is not graded.
- **Storage:** a `grades` table, one row for each copy: run, grade, letter, the two probabilities and the cost.
- **On the dashboard:** the Scoreboard adds the average grade, and an evaluation's page shows each claim's letter, grade and the two checks. The judge's cost is shown apart from the claim agent's.
- **Tests:** they never call Jev. pytest replaces the one call, and e2e points `OPENROUTER_URL` at a judge stand-in that answers `POST /api/alpha/decisions`.

### 5. The improver

It's the lab's improver inside the product:

```
handler: Start round ─▶ backend ─▶ agent's service (takes the one-run lock)
  first evaluations, if the current version lacks 1 on the evaluation set and 2 on the held-out set
  improver (create_agent, Luna at medium, the recipe in its instructions)
    read_results ─▶ propose_change ── pauses: change waiting ─▶ lock released
handler: Approve or Reject ─▶ backend ─▶ service records it, takes the lock, resumes
    run_evaluation: 1 on the evaluation set and 2 on the held-out set ─▶ the backend's verdict: kept or rolled back
    propose_recipe ── pauses: recipe waiting ─▶ lock released
handler: Approve or Reject ─▶ … ─▶ finished
```

**`agent/improver.py`, the sixth part of the agent:**
- **The agent:** a LangChain `create_agent` on `openai/gpt-6-luna` at `medium`, with `parallel_tool_calls=False`.
- **Middleware:**
  - `ModelCallLimitMiddleware` caps its model calls for each round, as the claim agent is capped at 30.
  - `HumanInTheLoopMiddleware` interrupts on `propose_change` and `propose_recipe`, allowing approve and reject.
  - A small `before_model` hook stops it once its round is stopped.
- **Its tools are the lab's four, with the lab's names:** `read_results`, `propose_change`, `run_evaluation` and `propose_recipe`.
- **The checkpointer:** its own `PostgresSaver` on Supabase, with `durability="sync"`. It's on the agent's pool of 4, which the improver shares with its evaluations' claim agents, one thread at a time.
- **Threads:** each round gets a new thread id, so a reseed never meets an old round's checkpoints.
- **Its instructions are written as goals and wrap the recipe.** They say:
  - what the claim agent works from: its instructions, the policy wording and the claims manual, the claim, the policy and the customer's earlier claims, and its tools for searching and reading sections and working out a payout
  - that a change never names a claim

  The recipe itself is data, so it can be a list of steps.
- **Langfuse:** each round's work goes in one session, `round-<id>`. Its evaluations' claims are tagged `round-<id>` as well as `run-<id>`.

**`agent/improver_api.py`, the improver's client:** the only module that calls the round operations. The claim agent's client in `agent/tools.py` has no way to the scores or the handlers' decisions, and a test checks that it never names those routes.

**What `read_results` sees** comes from `GET /api/runs/rounds/{id}/results`, built in the backend:
- **The current version:** its configuration, and its scores on both sets.
- **From its latest evaluation on the evaluation set:**
  - the wrong claims and the five right ones with the lowest grades
  - for each, the handler's decision, payout, reason and reference beside the agent's
  - the judge's letter and grade, and the two checks
- **The earlier rounds.**
- **The business's numbers:** the objectives, the noise, the tolerance and the rule.
- **The round:** what's left of its spending limit.
- **The models allowed.**
- **From the held-out set:** the scores only. A test checks that no held-out claim id, reason or answer appears anywhere in it.

**The round's records, kept by the backend:**
- **A `rounds` table:**
  - the round, its thread, and the recipe version it followed
  - a copy of the settings when it started
  - its stage and progress: first evaluations 1 to 3 of 3, improver working, change waiting, evaluations 1 to 3 of 3, verdict, recipe waiting, finished or stopped
  - the proposal waiting
  - the version tried and the improver's reason
  - the held-out scores before and after, the verdict and why
  - who started it and when it finished
- **A `round_decisions` table:** each approval or rejection, with the proposal, the handler, the reason and the time.
- **An `improver_calls` table:** the improver's tokens and cost, from OpenRouter's `usage.cost`.
- **What a round cost:** its improver calls, plus its evaluations' model calls and judge calls.

**What can't change:**
- The improver has no tool for the settings, the evaluation sets or the judge.
- `propose_change` only proposes.
- **On approval:** the backend makes the version `under_test`.
- **The verdict:** the backend makes it, never the improver:
  - **Kept:** the version becomes `current`.
  - **Rolled back:** the current version stays as it was.
- **A proposal outside the models allowed:** the service sends it straight back to the improver as a rejection, with the reason. A handler never sees it.

**The rule (`backend/rounds.py`):** a version is kept when:
- it meets the objectives, and
- at least one measure improves by more than its noise, and
- none gets worse by more than its tolerance.

These are measured on the average of its two held-out runs against the current version's scores. Accuracy and the grade compare as differences, and cost and time per claim as fractions of the old value.

It's rolled back when:
- it has no grade
- any of its evaluations was stopped
- the round can't afford to evaluate it

**The spending limit:**
- **What it covers:** the improver's calls, every evaluation in the round, including its first ones, and the judge.
- **The estimate before an evaluation:** its claims × the highest cost per claim seen so far for its model.
  - For a model with no runs yet, that's the current model's cost, scaled by the larger of the two price ratios.
  - `run_evaluation` is refused if the estimate is more than what's left.
- **During an evaluation:** the dispatcher checks before each claim. Once the round has spent its limit, no new claim starts, and the evaluation finishes as `stopped`.

**One thing at a time:**
- The service's `threading.Lock` is held by a dispatch, an evaluation, or a stretch of the improver's work. The improver's own evaluations run inside its stretch, so they're never refused.
- A start, an approval or a rejection while something else runs is refused with what's running, such as "Round 3's improver is working." or "A dispatch is running."
- While a round waits for a handler, the lock is free, so dispatches and evaluations can run.
- An approval refused this way records nothing.

**Approve and reject:**
- The dashboard posts to the backend (`Senior`), which passes it to the service with the handler.
- The service records the decision and the handler through the backend, then resumes the improver with `Command(resume={"decisions": [{"type": "approve"}]})`, or `reject` with the handler's reason.
- After a rejection the improver may propose again.
- A refusal from the service comes back to the dashboard.

**Stopping a round:**
- The backend marks it `stopped`, then refuses anything the round records, and tells the service.
- The service starts no more claims or model calls for it, and frees the lock when the work in hand ends.
- **Stopped before its verdict:** the version under test is rolled back and the current version stays.
- **Stopped after its verdict:** the verdict stands.

**After a restart:**
- A round that was working is stopped.
- A round waiting for approval stays waiting, since its checkpoint is on Supabase.

**A round where the improver proposes nothing** finishes with no version tried.

### 6. The pages, and the look

- **New pages:**
  - Sign in
  - Configuration (`#/configuration`)
  - Improvement (`#/improvement`)
  - Settings (`#/settings`)
- **The Improvement page shows:**
  - the open round's stage as a row of steps
  - the proposal waiting, with its diff and the model and effort before and after
  - Approve, and Reject with a reason
  - Start round and Stop round
  - the rounds so far, newest first
  - an SVG chart of each version tried, with its held-out accuracy and grade
  - the recipe's versions
- **Shared components** used by every page:
  - `PageHeader`: a title and one line on what the page is for
  - `ConfirmDialog`: the dashboard's own dialog, never `window.confirm`
  - `StatusBadge`: a color and a word
  - `DiffView`
  - `DataTable`: numbers right-aligned with their units
  - `Button`
  - empty, loading and error states that say what to do next
- **A confirmation** comes before any action that changes the agent or a setting.
- **Refreshing:** pages refresh without jumping. Rows have fixed heights, and the old data stays until the new data arrives.
- **Navigation:** shows where you are.
- **The brand:** everything follows `docs/BRAND.md` in light and dark mode and fits a laptop screen.
- **Existing pages:** they keep working exactly as they do and get the same header, spacing, tables and buttons.
- **A handler who isn't senior:** sees what they can't do and why, on a held payout, a round and the settings.

## The new API

The backend's handler actions:

| Operation | Route | Sign-in |
|---|---|---|
| `get_signed_in_handler` | `GET /api/me` | signed in |
| `get_settings` | `GET /api/settings` | none |
| `change_settings` | `POST /api/settings` | senior |
| `list_versions` | `GET /api/configurations` | none |
| `get_version` | `GET /api/configurations/{version}` | none |
| `get_agent_configuration` | `GET /api/configurations/{version}/agent` | none, no scores |
| `list_recipes` | `GET /api/recipes` | none |
| `list_rounds` | `GET /api/rounds` | none |
| `get_round` | `GET /api/rounds/{round_id}` | none |
| `start_round` | `POST /api/rounds` | senior |
| `decide_proposal` | `POST /api/rounds/{round_id}/decision` | senior |
| `stop_round` | `POST /api/rounds/{round_id}/stop` | senior |

The service's writes under `/api/runs/rounds`, used only by `agent/improver_api.py`:

| Operation | What it records |
|---|---|
| `open_round` | the round, its thread, its recipe and its copy of the settings |
| `record_round_stage` | the round's stage and progress |
| `record_proposal` | the proposal now waiting |
| `record_round_decision` | an approval or a rejection, with the handler |
| `check_round_spending` | whether an evaluation fits what's left of the limit |
| `record_verdict` | the version kept or rolled back, by the backend's rule |
| `finish_round` | the round finished |
| `record_improver_call` | the improver's tokens and cost |
| `read_round_results` | the improver's view of the results |

The agent's service gains `start_round`, `decide_proposal` and `stop_round`.

## Phase 1: Handlers sign in

**What it builds:**
- `backend/auth.py`, with the `SignedIn` and `Senior` dependencies
- `get_signed_in_handler`
- the handlers' emails, and Marcus and Priya set to `false`
- sign-off as the signed-in handler
- the sign-in page and the header in the dashboard, with `auth.ts`
- the Supabase Auth stand-in, with every e2e spec signing in

**Why first:** every page after this is built and tested signed in.

- [x] `uv add "pyjwt[crypto]"` and `npm install @supabase/supabase-js` are in `pyproject.toml` and `package.json`.
- [x] pytest: `start_dispatch`, `start_evaluation` and `sign_off_claim` each return 401 with no token, with an expired token, with a token signed by another key and with the wrong audience. They return 403 for an email that isn't a handler.
- [x] pytest: a sign-off by Dana Whitfield's token records `HND-01` and pays as before. Marcus Oyelaran's token gets 403 with "Marcus Oyelaran can't sign off payouts over the limit", and nothing changes on the claim.
- [x] pytest: `get_signed_in_handler` returns the handler, with `can_approve_over_limit`. `sign_off_claim`'s input has no `handler_id`.
- [x] vitest: without a session, the app shows the sign-in page and no other page. A failed sign-in shows Supabase's message. Signed in, the header shows "Dana Whitfield, Senior Claims Handler" and **Sign out**, which returns to the sign-in page. Every action sends `Authorization: Bearer …`.
- [x] vitest: signed in as Marcus Oyelaran, a held payout's page says that only a handler who can sign off over the limit can sign it off, and has no sign-off button.
- [x] e2e: the stand-in serves the public keys and answers the browser's cross-origin check. Each spec signs in through the sign-in page. A sign-off records the signed-in handler.
- [x] `npm run check` is green, with no Vite `.env` loading in Vitest or e2e (`envDir` off).
- [x] `docs/STATUS.md` is updated, and the phase is committed.

## Phase 2: Settings, the approval limit and the appearance

**What it builds:**
- `data/improvement.json`
- the `setting_changes` table
- `get_settings` and `change_settings`
- the approval limit stored with each decision
- the Settings page, with the models allowed read only and the appearance switch

**Why now:** the improver works to these numbers, and the Settings page is the first new page.

- [x] pytest: seeding writes the first settings: approval limit $1,000, objectives `accuracy 0.6` and `grade 1.0`, the lab's noise and tolerance, a spending limit of $0.50 and 25 agents at once.
- [x] pytest: `change_settings` by Dana Whitfield adds a row with her id and the time. Marcus Oyelaran gets 403 and nothing is recorded. Values outside sensible bounds get 422, such as a negative limit or 0 agents.
- [x] pytest: after the limit changes from $1,000 to $2,000, a claim decided before still needs a sign-off to pay $1,500. A claim decided after pays $1,500 with no sign-off. `work_out_payout` reports the new limit.
- [x] pytest: with `MODEL_NAME` set, the models allowed are that one model at `default` at a price of 0.
- [x] vitest: the Settings page shows every setting with who last changed it and when, and the models allowed with their efforts and prices.
  - Dana Whitfield can edit and save, after the dashboard's own confirmation dialog.
  - Marcus Oyelaran sees the values with the reason he can't change them.
- [x] vitest: the appearance switch (light, dark, same as the computer) sets `data-theme` on the page and is remembered in `localStorage`.
- [x] e2e: Dana Whitfield changes the spending limit and sees it saved after a reload, and switches to dark and back.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 3: The configuration in versions

**What it builds:**
- the `configurations` and `recipes` tables, with version 1 of each seeded
- `config_version` on runs
- the service building each run's claim agents from its version
- `get_agent_configuration` in place of `get_instructions`
- the version scores and the diffs
- the Configuration page in place of the Instructions page

**Why now:** the judge and the improver both work with versions.

- [x] pytest: seeding makes configuration version 1 from `backend/instructions/claim.md`, with `openai/gpt-6-luna` at `low` and state `current`, and recipe version 1 from `backend/instructions/recipe.md`.
- [x] pytest: `open_dispatch` and `open_evaluation` record the current version on the run.
- [x] pytest: `get_agent_configuration` returns the instructions, model and effort only, with no scores.
- [x] pytest: a version's scores average only finished whole-set evaluations that rounds ran on it. A tiny one, a stopped one and one started on the Scoreboard are left out (worked out by hand in the test).
- [x] pytest: `get_version` returns the change from the version before as diff lines marked added, removed and same.
- [x] agent pytest, on a stub model: a dispatch builds its claim agents from the run's version, with the model and effort a stub records. The claim agent reads the version's instructions. A run with no reasoning effort records `default`.
- [x] agent pytest: `test_the_claim_agent_cant_read_the_scoreboard` checks that `agent/tools.py`, `graph.py`, `main.py`, `harness.py` and `dispatcher.py` name no evaluation, round, configuration-list or handler-decision route.
- [x] vitest: the Configuration page shows the current version's instructions, model and effort. It lists every version with its state and held-out scores ("No held-out runs yet" for version 1), and a version's diff in color. The Instructions link is gone from the navigation.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 4: The judge

**What it builds:**
- `backend/judge.py`
- the `grades` table and the `reference` column
- grading in `finish_run`
- the grade on the Scoreboard and on an evaluation's page
- the judge stand-in for e2e

**Why now:** the improver's view and the rule both need the grade.

- [x] pytest, with the one Jev call replaced:
  - the letter is the level with the highest probability, even where the rounded score would say another, such as a score of 1.6 with C most likely
  - the two checks keep their probabilities
  - the judge's cost is recorded on the run, apart from the claim agent's
- [x] pytest: an undecided copy gets F with no call. A call that raises or times out leaves the claim not graded, and it's left out of the average. A run with no graded claims has no grade.
- [x] pytest: `finish_run` on 25 copies with a stub that sleeps 1 second finishes in under 5 seconds, so the calls run in parallel. With `MODEL_NAME` set, the stub is never called.
- [x] pytest: Jev's address comes from `OPENROUTER_URL`, read once, and the call has `timeout_ms=10000` and no retries.
- [x] vitest: the Scoreboard shows the average grade beside the other measures ("Not graded" when there's none). An evaluation's page shows each claim's letter and grade, "Same grounds" and "Same section" as yes or no, and the judge's cost.
- [x] e2e: an evaluation finished through the API is graded by the judge stand-in, and its page shows the grades.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 5: The improver

**What it builds:**
- the backend:
  - `backend/rounds.py`, with the rule and the round's records
  - the `rounds`, `round_decisions` and `improver_calls` tables
  - the round operations, the improver's view, and the spending checks
- the agent:
  - `agent/improver.py` and `agent/improver_api.py`
  - the service's `start_round`, `decide_proposal` and `stop_round`, and the lock naming what runs
  - the dispatcher checking the round's limit and stop before each claim

**Why now:** the page in Phase 6 shows what this records.

- [x] pytest, `backend/rounds.py`'s rule with measures worked out by hand:
  - a version kept on accuracy +0.12
  - one rolled back when cost per claim more than doubles (×2.1 against a tolerance of 1.0)
  - one rolled back for missing the grade's floor
  - one rolled back with no grade
  - one rolled back for no improvement beyond the noise
- [x] pytest: the improver's view has the wrong claims and the five least well explained, with the handler's reason and reference and the judge's checks. No held-out claim id, reason, decision or payout appears anywhere in its JSON.
- [x] pytest: a proposal recorded changes no version. An approval makes it `under_test`. A kept verdict makes it `current`, and a rolled-back one leaves the current version as it was.
- [x] pytest: an evaluation the round can't afford is refused with the estimate and what's left. The estimate for an untried model scales by the larger price ratio. A version the round can't afford is rolled back.
- [x] pytest: a stopped round refuses every write (409). Stopping before the verdict leaves the current version, and stopping after keeps the verdict. A round keeps its copy of the settings after they change.
- [x] agent pytest, on a stub improver model and a stub claim model, against the backend's test client:
  - a round runs the first evaluations (3 of 3), proposes, and waits
  - an approval runs 1 + 2 evaluations and gets a verdict
  - the recipe proposal waits, and its approval finishes the round
  - every evaluation records the version under test and `round_id`
- [x] agent pytest: a rejection's reason reaches the improver as its tool result, and it proposes again. A proposal of `anthropic/claude-x` goes back to the improver and never becomes waiting. An approval while a dispatch holds the lock is refused with "A dispatch is running.", and nothing is recorded.
- [x] agent pytest: once the round has spent its limit, no new claim starts in its evaluation, and the evaluation finishes `stopped`. A stopped round starts no more claims or model calls, and the lock is freed.
- [x] agent pytest: the improver's waiting checkpoint survives building a new service, and resumes. The improver's config has `parallel_tool_calls=False`, a model-call limit and the `round-<id>` session.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 6: The Improvement page

**What it builds:** `#/improvement`, with the round's steps as they happen, the proposal with its diff, approve and reject with confirmation, start and stop, the rounds, the chart and the recipes.

**Why now:** the round's records exist from Phase 5.

- [x] vitest: each stage shows as it happens:
  - first evaluations 2 of 3
  - improver working
  - change waiting
  - evaluations 1 of 3
  - verdict
  - recipe waiting
  - finished
  - stopped
- [x] vitest: a waiting change shows the diff, the model and effort before and after, and the improver's reason. **Approve** and **Reject** each open the dashboard's dialog, and Reject needs a reason. A refusal from the backend shows its message.
- [x] vitest: the rounds list shows, newest first, each round's held-out scores before and after, its verdict and why, its cost, and who approved what. The chart draws one point per version tried, for accuracy and the grade. The recipe's versions open to their diffs.
- [x] vitest: signed in as Marcus Oyelaran, Start round, Stop round, Approve and Reject are replaced by why he can't.
- [x] e2e: the test plays a round out through the `/api/runs/rounds` operations up to a waiting change. Dana Whitfield approves it on the page, and the agent stand-in records `POST /rounds/{id}/decision` with her handler id.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 7: The look of the whole dashboard

**What it builds:** the shared components from decision 6, used on every page, and small improvements to the queue, claim, Scoreboard and evaluation pages. Nothing changes how they work.

**Why now:** every page exists, so they can be made consistent together.

- [x] Every page has the same `PageHeader` and spacing, and the navigation marks the current page.
- [x] Every table right-aligns numbers with their units. Every status is a `StatusBadge`, with a color and a word.
- [x] Every page has loading, empty and error states that say what to do next.
- [x] Every action that changes the agent or a setting confirms in `ConfirmDialog`. There's no `window.confirm` in `dashboard/`.
- [x] Refreshing every two seconds keeps the layout still. vitest checks that a page keeps its rows while a refresh is in flight.
- [x] Every existing vitest and e2e test passes, unchanged except for headings that moved into `PageHeader`.
- [x] In a browser driven by the project's own Playwright (the MCP server's was in use), against the e2e stand-ins, each page looks right at 1440×900 in light and dark mode.
- [x] `npm run check` is green. `docs/STATUS.md` is updated, and the phase is committed.

## Phase 8: The live runs, the design review and the documents

**The runs, on Supabase with the real model:** after one `npm run seed`, with `npm run dev` running, checked through the Playwright and Supabase MCP servers, and only these runs.

**As it went:** the Playwright MCP server's browser was in use, so the project's own Playwright drove the dashboard. The first round jammed the backend and stopped, which showed two faults, now fixed (see `docs/STATUS.md`), so the round 1 and round 2 below are rounds 2 and 3 in our records.

- [x] Rodney's setup is in place:
  - `uv run --env-file .env` confirms the three variables are set, without printing them
  - each handler can sign in
  - sign-ups are off
  - the key has a credit limit
- [x] Signed in as Dana Whitfield, round 1 runs from the Improvement page:
  - version 1's first evaluations show 1, 2, 3 of 3
  - the first proposal is rejected with a reason
  - the next one is approved
  - its evaluations run, and the verdict shows
  - the recipe is approved
- [x] Round 2 runs the same way, approving everything.
- [x] After both rounds, the page shows each round's scores before and after, its verdict and its cost. The Configuration page shows the versions and their diffs.
- [x] Through Langfuse's API, each round's improver traces are found in one session, `round-<id>`.
- [x] The report says how far version 1's two held-out runs differed on accuracy, grade, cost and time per claim, beside the noise and the tolerance.
- [x] A dispatch at N=25 runs on the current version, and its run shows that version.
- [x] Signed in as Marcus Oyelaran, a payout waiting for sign-off can't be signed off, and the settings can't be changed, each with the reason. Signed in as Dana Whitfield, the same payout is signed off and paid.
- [x] Screenshots of every page in light and dark mode are taken. A fresh subagent reviews them once, as a senior product designer, against `docs/BRAND.md` and the brief's point 8, and what it finds is fixed and checked again.
- [x] The report says what the live checks spent, from our records and the OpenRouter key's usage. It should be under $1 on GPT-6 Luna.

**The documents:**

- [x] `docs/SPEC.md`:
  - **The two changes to its Rules:** the approval limit is now a setting, and the improver reads the evaluation set's handlers' decisions while the claim agent never does.
  - **Also updated:** sign-in, the improver, and what the team needs to see.
- [x] `docs/TECH_STACK.md`: covers sign-in, the settings, versions, the judge, the improver and its client, and the new environment variables.
- [x] `docs/PROCESS.md`: covers the stand-ins, `HANDLER_PASSWORD` for the browser checks, and the live runs.
- [x] `docs/CODE_STANDARDS.md`: gains rules 11 to 13 and "The agent's six parts".
- [x] `docs/STATUS.md`: has the runs, the costs and the known limits.
- [x] `data/README.md`: covers `data/improvement.json` and the handlers' emails.
- [x] `npm run check` is green, and the phase is committed.
