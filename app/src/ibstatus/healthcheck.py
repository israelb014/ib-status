"""Container health checks without curl (images stay minimal).

python -m ibstatus.healthcheck api      -> GET http://127.0.0.1:8000/healthz
python -m ibstatus.healthcheck worker   -> heartbeat file newer than 3 intervals
"""

from __future__ import annotations

import sys
import urllib.request

from ibstatus.config import load_settings
from ibstatus.worker import heartbeat_age


def check(kind: str) -> bool:
    if kind == "api":
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/healthz", timeout=3) as r:
                return bool(r.status == 200)
        except OSError:
            return False
    if kind == "worker":
        s = load_settings()
        return heartbeat_age(s.heartbeat_file) < max(180.0, 3 * s.check_interval)
    return False


if __name__ == "__main__":  # pragma: no cover
    sys.exit(0 if check(sys.argv[1] if len(sys.argv) > 1 else "api") else 1)
