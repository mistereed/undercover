"""Run the queue, or work named claims, from the command line."""

import argparse

from agent import main, tools
from agent.queue import (
    carry_on_stopped,
    finish_stopped_run,
    run_queue,
    waiting_claims,
    work_one,
)


def work(claim_id: str) -> str:
    """Work one claim if it's waiting, and sum up the result."""
    with tools.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return f"{claim_id}  {response.json()['detail']}"
    if response.json()["status"] != "waiting":
        return f"{claim_id}  skipped, already {response.json()['status']}"
    return work_one(claim_id)


def run(args: list[str]) -> None:
    """Run the queue, capped or not, or work the claims named."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_ids", nargs="*", help="claims to work, such as CLM-1001")
    parser.add_argument("--cap", type=int, help="the most claims this run may start")
    options = parser.parse_args(args)
    try:
        work_queue(options.claim_ids, options.cap)
    finally:
        main.flush_traces()


def work_queue(claim_ids: list[str], cap: int | None) -> None:
    """Carry on with any claim left in progress, then work the claims named, or run
    the queue capped at a number of claims."""
    for carried_on in carry_on_stopped():
        print(f"Carried on: {carried_on}", flush=True)
    finished = finish_stopped_run()
    if finished:
        print(finished, flush=True)
    for claim_id in claim_ids:
        print(work(claim_id), flush=True)
    if claim_ids:
        return
    cap = cap or len(waiting_claims())
    if cap < 1:
        print("No claims are waiting.")
        return
    print(f"Running the queue, capped at {cap} claims.", flush=True)
    print(run_queue(cap), flush=True)
