"""Dependency-free rate limiting for ANSAPRA.

Scope: this guard lives in process memory, so with N gunicorn workers the
effective ceiling is N times the configured value. That is acceptable as an
abuse brake, not as a billing guarantee. For exact quotas move the counters
into Redis or the user record.

Usage:
    @app.route('/api/interpret', methods=['POST'])
    @limit('interpret', 10, window=3600, scope='user')
    def interpret(): ...
"""

from __future__ import annotations

import threading
import time
from collections import deque
from functools import wraps

from flask import jsonify, request, session

_STATE: dict[tuple[str, str], deque] = {}
_LOCK = threading.Lock()
_MAX_TRACKED_KEYS = 20_000


def _client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def _client_key(scope: str) -> str:
    if scope == "user" and session.get("user_email"):
        return "user:" + str(session["user_email"])
    return "ip:" + _client_ip()


def limit(name: str, max_calls: int, window: int = 3600, scope: str = "ip"):
    """Sliding-window limiter keyed by session user (scope='user') or client IP."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = (name, _client_key(scope))
            now = time.monotonic()

            with _LOCK:
                if len(_STATE) > _MAX_TRACKED_KEYS:  # cheap bound against memory growth
                    _STATE.clear()
                bucket = _STATE.setdefault(key, deque())
                while bucket and bucket[0] <= now - window:
                    bucket.popleft()
                if len(bucket) >= max_calls:
                    retry_after = int(bucket[0] + window - now) + 1
                    return (
                        jsonify({
                            "success": False,
                            "message": "请求过于频繁，请稍后再试 / Too many requests, please retry later",
                            "retry_after": retry_after,
                        }),
                        429,
                        {"Retry-After": str(retry_after)},
                    )
                bucket.append(now)

            return fn(*args, **kwargs)

        return wrapper

    return decorator
