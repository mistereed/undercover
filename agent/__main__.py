"""`uv run -m agent` works every waiting claim; `uv run -m agent CLM-1001` works one."""

import sys

from agent.cli import work_queue

work_queue(sys.argv[1:])
