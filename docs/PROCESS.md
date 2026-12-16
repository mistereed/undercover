# Process

`uv sync` and `npm install` at the repo root install everything, including a git pre-commit hook. `npm run dev` starts three parts: the backend on port 8000, the agent's service on port 8002, which runs dispatches, evaluations and the improver's rounds, and the dashboard on port 5173, with the backend and the agent on Supabase from `.env`. `npm run seed` seeds Supabase afresh, with every claim waiting and the labelled sets stored.

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests, on a SQLite database and ports of their own, with stand-ins for the agent's service, Supabase Auth and the judge

It needs no `.env` and never touches Supabase, OpenRouter or Langfuse.

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When asked to plan, as in "Please plan the pilot", write the plan to `docs/PLAN.md` and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Tick off its criteria in `docs/PLAN.md` and update `docs/STATUS.md`.
4. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

A build that changes how claims are worked ends with a live run on Supabase with the real model, checked through the Playwright and Supabase MCP servers: one `npm run seed`, then dispatches started on the dashboard, with the brief saying which. Keep to the runs the brief asks for, as each costs money. The browser checks sign in as a handler with `HANDLER_PASSWORD`, passed with `uv run --env-file .env` and never printed. Saving a Python file restarts the services, which stops any run, so don't edit one while a run is going. Report what the runs spent, from our records and from the OpenRouter key's usage.

When the last phase is done, run `npm run check` and report the results. Also write a short walkthrough: each phase, the key files it added and the main design choices, with the reason for each.

## Rules

- Add tests with each change. Tests never call a model; use a stub model. Nor do they call the judge or Supabase.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Never push.
- Don't open `data/evals/` unless you're asked to.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
