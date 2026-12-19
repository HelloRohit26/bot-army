"""Latency histogram with ~3% precision and constant memory, mergeable across processes.
(Storing every latency of a 10,000-user test would take gigabytes; buckets take kilobytes.)"""

import math

BASE = 1.03
MIN_MS = 0.1
_LOG = math.log(BASE)


def bucket_of(ms: float) -> int:
    if ms < MIN_MS:
        return 0
    return int(math.log(ms / MIN_MS) / _LOG) + 1


def value_of(bucket: int) -> float:
    return MIN_MS / 2 if bucket == 0 else MIN_MS * BASE ** (bucket - 0.5)


class Histogram:
    __slots__ = ("counts", "n", "total", "max")

    def __init__(self):
        self.counts: dict[int, int] = {}
        self.n = 0
        self.total = 0.0
        self.max = 0.0

    def add(self, ms: float) -> None:
        b = bucket_of(ms)
        self.counts[b] = self.counts.get(b, 0) + 1
        self.n += 1
        self.total += ms
        if ms > self.max:
            self.max = ms

    def merge(self, d: dict) -> None:
        for b, c in d.get("c", {}).items():
            b = int(b)
            self.counts[b] = self.counts.get(b, 0) + c
        self.n += d.get("n", 0)
        self.total += d.get("sum", 0.0)
        self.max = max(self.max, d.get("max", 0.0))

    def to_dict(self) -> dict:
        return {"c": self.counts, "n": self.n, "sum": self.total, "max": self.max}

    def percentile(self, p: float) -> float:
        if not self.n:
            return 0.0
        rank = max(1, math.ceil(p / 100 * self.n))
        seen = 0
        for b in sorted(self.counts):
            seen += self.counts[b]
            if seen >= rank:
                return round(min(value_of(b), self.max), 1)
        return round(self.max, 1)

    @property
    def avg(self) -> float:
        return round(self.total / self.n, 1) if self.n else 0.0

    @classmethod
    def from_dict(cls, d: dict) -> "Histogram":
        h = cls()
        h.merge(d)
        return h
