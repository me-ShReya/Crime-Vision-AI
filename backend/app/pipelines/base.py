"""Shared result envelope for every analytical module.

Every pipeline returns a ModuleResult so the API, UI, and PDF report can
treat five heterogeneous models as one uniform surface.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

DEVICE = "cpu"


@dataclass
class ModuleResult:
    module: str
    label: str
    confidence: float | None
    model_name: str
    provenance: str
    outputs: dict[str, Any] = field(default_factory=dict)
    inputs: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    latency_ms: int = 0
    model_version: str = "1.0"

    def envelope(self) -> dict[str, Any]:
        return {
            "model": {
                "name": self.model_name,
                "provenance": self.provenance,
                "version": self.model_version,
            },
            "runtime": {"device": DEVICE, "latency_ms": self.latency_ms},
            "inputs": self.inputs,
            "outputs": {"label": self.label, "confidence": self.confidence, **self.outputs},
            "limitations": self.limitations,
            "warnings": self.warnings,
            "artifacts": self.artifacts,
        }


@contextmanager
def stopwatch(result: ModuleResult) -> Iterator[ModuleResult]:
    """Record wall-clock latency on the result, even when the body raises."""
    started = time.perf_counter()
    try:
        yield result
    finally:
        result.latency_ms = int((time.perf_counter() - started) * 1000)


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def round_scores(scores: dict[str, float], digits: int = 4) -> dict[str, float]:
    return {k: round(float(v), digits) for k, v in scores.items()}
