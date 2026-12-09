"""`uv run -m agent` runs the queue, `--cap 5` caps it, `CLM-1001` works one claim."""

import sys

from agent.cli import run

run(sys.argv[1:])
