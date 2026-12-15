# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.
7. Name things in the business's words: claim, policy, payout, sign-off, handler.
8. Python: type hints on every function signature.
9. The dispatcher reaches the claim agent only through `harness.work_claim`.
10. Each process keeps to at most 4 database connections.

## The agent's five parts

- The claim graph: `agent/graph.py` and `agent/tools.py`
- The harness: `agent/main.py` and `agent/harness.py`
- The command line: `agent/cli.py` and `agent/__main__.py`
- The service: `agent/service.py`
- The dispatcher: `agent/dispatcher.py`
