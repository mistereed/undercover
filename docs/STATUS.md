# Status

The claims pilot, built from `docs/PLAN.md`. Phases 1 and 2 of 6 are done.

## What's built

- `backend/`: FastAPI on SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`). It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording and the agent's instructions (`backend/instructions.md`). It never reads `data/evals/` and leaves out `data/security/`.
- The sign-off rule is in the backend: `pay_claim` refuses any amount over the $1,000 limit (from `data/company.json`), and only a handler's sign-off pays an approval over it. A claim goes `waiting` → `in_progress` → `awaiting_sign_off` or `decided`.
- `agent/`: the hello-world skeleton, still to be built.
- `dashboard/`: the hello-world skeleton, still to be built.

## Commands

- `npm run dev`: starts the backend (port 8000) and the dashboard (http://localhost:5173). The backend seeds the database if it doesn't exist.
- `uv run -m backend.seed`: resets the queue, with every claim waiting.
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
