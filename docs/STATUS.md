# Status

The claims pilot, built from `docs/PLAN.md`. Phase 1 of 6 is done.

## What's built

- `backend/`: FastAPI on SQLite (`backend/undercover.db`, or the path in `UNDERCOVER_DB`). It holds the claims queue, policies, customers and handlers from `data/`, and serves the policy wording and the agent's instructions (`backend/instructions.md`). It never reads `data/evals/` and leaves out `data/security/`.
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
