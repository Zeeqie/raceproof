"""Readiness check for DynamoDB Local, shared by make ddb-up, the tests and E4.

"Ready" means the server returned an HTTP response, not that its port
accepts TCP connections: Docker Desktop's port forwarder accepts connections
before the server inside the container is listening (docs/incidents.md
INC-3). Any status code counts; DynamoDB answers a bare POST with 400.
No boto3 needed.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request


def is_ready(endpoint: str, timeout: float = 2.0) -> bool:
    req = urllib.request.Request(endpoint, data=b"{}", method="POST")
    try:
        urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError:
        return True  # an HTTP error status is still an answer from the server
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return False
    return True


def wait_until_ready(endpoint: str, timeout: float = 60.0, interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_ready(endpoint):
            return True
        time.sleep(interval)
    return False
