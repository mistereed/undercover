"""`uv run -m agent` runs the queue, `--cap 5` caps it, `CLM-1001` works one claim."""

import sys

from dotenv import load_dotenv

load_dotenv(override=True)

from agent.cli import run  # noqa: E402 - the environment comes first

run(sys.argv[1:])
