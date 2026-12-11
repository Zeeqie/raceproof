"""Wait until DynamoDB Local answers HTTP, not just until its port is open.

Docker Desktop's port forwarder accepts TCP connections before the server
inside the container is listening, so a plain socket connect succeeds too
early and the first request is dropped. Here "ready" means a real HTTP
response: any status code (DynamoDB answers a bare POST with 400) counts.

Usage: python scripts/wait_for_ddb.py [endpoint] [timeout_seconds]
"""

from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request


def is_ready(endpoint: str) -> bool:
    req = urllib.request.Request(endpoint, data=b"{}", method="POST")
    try:
        urllib.request.urlopen(req, timeout=2)
    except urllib.error.HTTPError:
        return True  # an HTTP error status is still an answer from the server
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return False
    return True


def main(argv: list[str]) -> int:
    endpoint = argv[1] if len(argv) > 1 else "http://127.0.0.1:8000"
    timeout = float(argv[2]) if len(argv) > 2 else 60.0
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_ready(endpoint):
            print(f"DynamoDB Local is answering on {endpoint}")
            return 0
        time.sleep(0.5)
    print(f"DynamoDB Local did not answer on {endpoint} within {timeout:.0f} s", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
