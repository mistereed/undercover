# Status

The claims pilot, built from `docs/PLAN.md`. Phases 1 to 5 of 6 are done.

## What's built

- `backend/`: FastAPI on SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`). It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording and the agent's instructions (`backend/instructions.md`). It never reads `data/evals/` and leaves out `data/security/`.
- The sign-off rule is in the backend: `pay_claim` refuses any amount over the $1,000 limit (from `data/company.json`), and only a handler's sign-off pays an approval over it. A claim goes `waiting` → `in_progress` → `awaiting_sign_off` or `decided`.
- `agent/`: the UnderCover Agent, LangChain's `create_agent` on OpenRouter (GPT-6 Luna at low reasoning, or `MODEL_NAME`). Its tools reach the backend's API only: `get_claim`, `get_policy`, `get_customer`, `get_policy_wording`, `record_decision` and `pay_claim`. It fetches its instructions from the backend at the start of each run and posts each step as it works. The entry point is `run(claim_id, thread_id)` in `agent/main.py`.
- `dashboard/`: React, Vite and TypeScript in the brand from `docs/BRAND.md`, light and dark. Three pages, on hash routes: the queue (`#/`), every claim with where it stands, refreshing every two seconds; a claim (`#/claims/CLM-1001`) in full, with the policy, the customer's earlier claims, the agent's decision and payment, its steps as it works (refreshing every second), and a sign-off panel when a payout over the limit is waiting; and the agent's instructions (`#/instructions`), read only.
- `e2e/`: Playwright tests on their own database (`e2e/undercover-e2e.db`) and ports (backend 8001, dashboard 5174), seeded fresh each run, so `npm run check` never touches the data of `npm run dev`.

## Commands

- `npm run dev`: starts the backend (port 8000) and the dashboard (http://localhost:5173). The backend seeds the database if it doesn't exist.
- `uv run -m backend.seed`: resets the queue, with every claim waiting. A decided claim is final, so reseed to run the queue again.
- `uv run -m agent`: works every waiting claim in queue order, one line per claim. Needs the backend running.
- `uv run -m agent CLM-1001`: works one claim.
- `npm run check`: every check.

## The API

| Operation | Route |
|---|---|
| `list_claims` | `GET /api/claims` |
| `get_claim` | `GET /api/claims/{claim_id}` |
| `get_policy` | `GET /api/policies/{policy_id}` |
| `get_customer` | `GET /api/customers/{customer_id}` |
| `get_policy_wording` | `GET /api/policy-wording` |
| `list_handlers` | `GET /api/handlers` |
| `get_instructions` | `GET /api/instructions` |
| `start_claim` | `POST /api/claims/{claim_id}/start` |
| `add_step` | `POST /api/claims/{claim_id}/steps` |
| `record_decision` | `POST /api/claims/{claim_id}/decision` |
| `pay_claim` | `POST /api/claims/{claim_id}/payment` |
| `sign_off_claim` | `POST /api/claims/{claim_id}/sign-off` |
