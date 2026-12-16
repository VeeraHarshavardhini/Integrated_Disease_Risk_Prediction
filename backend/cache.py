"""Tiny in-memory TTL cache for slow external API calls (Open-Meteo, Nominatim)."""

import time
from functools import wraps

_STORE: dict = {}


def ttl_cache(seconds: int, maxsize: int = 500):
    """Cache a function's result for `seconds`, keyed by its arguments."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = (fn.__module__, fn.__qualname__, args, tuple(sorted(kwargs.items())))
            now = time.time()
            hit = _STORE.get(key)
            if hit and hit[0] > now:
                return hit[1]
            result = fn(*args, **kwargs)
            if len(_STORE) >= maxsize:
                expired = [k for k, v in _STORE.items() if v[0] <= now]
                for k in expired or [next(iter(_STORE))]:
                    _STORE.pop(k, None)
            _STORE[key] = (now + seconds, result)
            return result

        return wrapper

    return decorator