"""Sliding one-minute call counter. In memory: one service process serves everyone."""
import math
import threading
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key, limit, now, window=60):
        """Returns 0 if the call is allowed (and counts it), else seconds to wait."""
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(1, math.ceil(q[0] + window - now))
            q.append(now)
            return 0
