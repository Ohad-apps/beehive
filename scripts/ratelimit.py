#!/usr/bin/env python3
"""Shared NVIDIA request rate limiter for one beehive factory run.

NVIDIA allows 40 requests/minute on Ohad's account. Tokens are
effectively unlimited; requests are the scarce resource. This limiter
is a sliding-window token bucket shared by every bee in the run:
designer, engineer, programmer (via the local proxy in programmer.py),
critic/visual judge, plus every retry, fallback and continuation call.

Policy: QUEUE, NEVER DROP. If 45 requests are needed, 40 go out in the
first minute and the remaining 5 wait for the next minute. No step is
skipped, shortened or economized to fit the rate; acquire() simply
blocks until a slot frees.
"""
import threading
import time
from collections import deque

MAX_PER_MINUTE = 40
WINDOW_S = 60.0


class RateLimiter:
    """Thread-safe sliding window: at most `limit` entries per `window`."""

    def __init__(self, limit=MAX_PER_MINUTE, window=WINDOW_S,
                 now=time.monotonic, sleep=time.sleep, log=None):
        self.limit = int(limit)
        self.window = float(window)
        self._now = now
        self._sleep = sleep
        self._log = log or (lambda *a: None)
        self._lock = threading.Lock()
        self._entries = deque()  # monotonic timestamps, oldest first
        self.total = 0           # every request that went through
        self.peak_per_minute = 0  # max entries seen inside any window
        self.waited_s = 0.0      # total time spent queued

    def _prune(self, t):
        while self._entries and t - self._entries[0] >= self.window:
            self._entries.popleft()

    def acquire(self, label="nvidia"):
        """Block until a slot is free, then record this request.

        Returns seconds waited (0.0 when a slot was immediately free).
        Never drops: the caller always proceeds eventually.
        """
        waited = 0.0
        while True:
            with self._lock:
                t = self._now()
                self._prune(t)
                if len(self._entries) < self.limit:
                    self._entries.append(t)
                    self.total += 1
                    self.peak_per_minute = max(self.peak_per_minute,
                                               len(self._entries))
                    self.waited_s += waited
                    return waited
                # Window full: wait until the oldest entry expires.
                delay = self.window - (t - self._entries[0]) + 0.01
            self._log(f"rate limiter: {label} queued, {self.limit}/"
                      f"{int(self.window)}s window full, waiting "
                      f"{delay:.1f}s (queue, never drop)")
            self._sleep(delay)
            waited += delay

    def snapshot(self):
        with self._lock:
            self._prune(self._now())
            return {"limit_per_minute": self.limit,
                    "requests_total": self.total,
                    "peak_per_minute": self.peak_per_minute,
                    "queued_wait_s": round(self.waited_s, 1),
                    "in_window_now": len(self._entries)}
