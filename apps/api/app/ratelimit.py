import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Small in-memory limiter.

    Per process only: fine for one instance; use a shared store before scaling out.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


enquiry_limiter = SlidingWindowLimiter()
