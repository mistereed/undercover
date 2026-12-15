"""Work named claims from the command line, such as `uv run -m agent CLM-1001`."""

import argparse

from agent import graph, harness, main, tools

POOL_SIZE = 2


def work(claim_id: str) -> str:
    """Work one claim with no run: carry it on if it's in progress, start it if it's
    waiting, and sum up the result."""
    with tools.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return f"{claim_id}  {response.json()['detail']}"
    return harness.work_claim(claim_id, None)


def run(args: list[str]) -> None:
    """Work the claims named, one at a time, with at most two connections."""
    parser = argparse.ArgumentParser(
        prog="uv run -m agent",
        description="Work named claims. Dispatches start from the dashboard.",
    )
    parser.add_argument("claim_ids", nargs="+", help="claims to work, such as CLM-1001")
    options = parser.parse_args(args)
    graph.POOL_SIZE = POOL_SIZE
    try:
        for claim_id in options.claim_ids:
            print(work(claim_id), flush=True)
    finally:
        main.flush_traces()
