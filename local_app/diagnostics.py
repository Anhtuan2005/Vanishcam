"""Bounded scalar diagnostics; never stores images, faces or landmarks."""
from collections import defaultdict, deque
import time
import numpy as np


class Diagnostics:
    def __init__(self):
        self.samples = defaultdict(lambda: deque(maxlen=1800))
        self.frames = deque(maxlen=1800)
        self.process = None
        try:
            import psutil
            self.process = psutil.Process()
            self.process.cpu_percent()
        except ImportError:
            pass

    def record(self, name, seconds):
        self.samples[name].append(float(seconds) * 1000)

    def frame(self, now=None):
        self.frames.append(time.perf_counter() if now is None else now)

    def summary(self):
        report = {}
        for name, values in self.samples.items():
            report[name] = {"p50_ms": round(float(np.percentile(values, 50)), 2),
                            "p95_ms": round(float(np.percentile(values, 95)), 2),
                            "p99_ms": round(float(np.percentile(values, 99)), 2)}
        recent = [t for t in self.frames if t >= self.frames[-1]-2] if self.frames else []
        report["processed_fps"] = round((len(recent)-1)/max(.001, recent[-1]-recent[0]), 1) if len(recent) > 1 else 0
        if self.process:
            report["rss_mb"] = round(self.process.memory_info().rss / 1024 ** 2, 1)
            report["cpu_percent_one_core_100"] = self.process.cpu_percent()
        return report
