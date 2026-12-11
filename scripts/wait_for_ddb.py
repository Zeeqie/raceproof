"""Wait until DynamoDB Local answers HTTP, not just until its port is open.

The check itself is raceproof.ddb_local.is_ready (docs/incidents.md INC-3).

Usage: python scripts/wait_for_ddb.py [endpoint] [timeout_seconds]
"""

from __future__ import annotations

import sys

from raceproof.ddb_local import wait_until_ready


def main(argv: list[str]) -> int:
    endpoint = argv[1] if len(argv) > 1 else "http://127.0.0.1:8000"
    timeout = float(argv[2]) if len(argv) > 2 else 60.0
    if wait_until_ready(endpoint, timeout):
        print(f"DynamoDB Local is answering on {endpoint}")
        return 0
    print(f"DynamoDB Local did not answer on {endpoint} within {timeout:.0f} s", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
