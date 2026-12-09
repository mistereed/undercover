# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: two agents, both LangChain's `create_agent` on OpenRouter, reaching claims, documents and their instructions only through the backend's API.
  - The claim agent works one claim, with one entry point that takes a claim id and a thread id. It looks up the wording and the manual section by section.
  - The queue agent runs the queue. It hands each claim to a fresh claim agent through its `work_claim` tool and keeps its to-do list in the backend through `write_todos`.
  - Middleware: LangChain's `ModelRetryMiddleware` on both agents retries a model call that times out or errors; `ModelCallLimitMiddleware` stops a claim agent after 25 model calls; our own `MissedClaims` middleware sends the queue agent back if it tries to finish with a waiting claim within its cap.
  - Both use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
