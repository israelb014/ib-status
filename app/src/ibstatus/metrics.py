"""Prometheus collector backed by the check_results table.

The worker writes to Postgres; the API exposes metrics derived from it, so any
API replica returns the same numbers and nothing is lost on pod restarts.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from prometheus_client.core import (
    CounterMetricFamily,
    GaugeMetricFamily,
    HistogramMetricFamily,
    Metric,
)
from prometheus_client.registry import Collector

from ibstatus.repository import LATENCY_BUCKETS

RowsFn = Callable[[], list[dict[str, Any]]]


class CheckMetricsCollector(Collector):
    def __init__(self, rows_fn: RowsFn) -> None:
        self._rows_fn = rows_fn

    def collect(self) -> Iterator[Metric]:
        up = GaugeMetricFamily(
            "ibstatus_target_up", "1 if the latest check of the target succeeded", labels=["target"]
        )
        total = CounterMetricFamily(
            "ibstatus_checks", "Total number of checks performed", labels=["target"]
        )
        latency = HistogramMetricFamily(
            "ibstatus_check_latency_seconds", "HTTP check latency", labels=["target"]
        )
        for row in self._rows_fn():
            tid = str(row["target_id"])
            up.add_metric([tid], 1.0 if row["up"] else 0.0)
            total.add_metric([tid], float(row["total"]))
            buckets: list[tuple[str, float]] = [
                (str(b), float(c)) for b, c in zip(LATENCY_BUCKETS, row["buckets"], strict=True)
            ]
            buckets.append(("+Inf", float(row["latency_count"])))
            latency.add_metric([tid], buckets, float(row["latency_sum_ms"]) / 1000.0)
        yield up
        yield total
        yield latency
