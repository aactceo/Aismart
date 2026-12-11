from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Iterator

from .base import ProviderError


def _request(url: str, payload: dict, headers: dict | None) -> urllib.request.Request:
    return urllib.request.Request(url, data=json.dumps(payload).encode(),
                                  headers={"Content-Type": "application/json", **(headers or {})}, method="POST")


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: float = 300) -> dict:
    try:
        with urllib.request.urlopen(_request(url, payload, headers), timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code} from {url}: {e.read()[:300]!r}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ProviderError(f"cannot reach {url}: {e}") from e


def post_ndjson(url: str, payload: dict, headers: dict | None = None, timeout: float = 300) -> Iterator[dict]:
    """POST, then yield each JSON line of the reply as it arrives. timeout bounds each wait for data,
    so a long answer is fine as long as it keeps coming. Closing the generator drops the connection,
    which stops the work on the other side."""
    try:
        resp = urllib.request.urlopen(_request(url, payload, headers), timeout=timeout)
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code} from {url}: {e.read()[:300]!r}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ProviderError(f"cannot reach {url}: {e}") from e
    with resp:
        try:
            for line in resp:
                if line.strip():
                    yield json.loads(line)
        except (OSError, ValueError) as e:  # timeout, dropped connection, garbage
            raise ProviderError(f"connection to {url} broke: {e}") from e


def get_ok(url: str, timeout: float = 2) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False
