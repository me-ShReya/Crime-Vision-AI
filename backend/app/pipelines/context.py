"""Inputs handed to a pipeline by the worker.

A pipeline never touches the database. It receives paths, writes artifacts into
``artifact_dir``, and returns a :class:`ModuleResult`. That keeps every module
unit-testable without FastAPI or SQLite.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PipelineContext:
    evidence_id: int
    case_id: int
    module: str
    path: Path
    filename: str
    mime: str
    modality: str
    artifact_dir: Path
    pair_path: Path | None = None
    pair_filename: str | None = None
    params: dict[str, Any] = field(default_factory=dict)

    def artifact(self, name: str) -> Path:
        target = self.artifact_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def register(
        self,
        result,
        name: str,
        kind: str,
        label: str,
    ) -> None:
        """Record an artifact the pipeline has already written."""
        result.artifacts.append({"name": name, "kind": kind, "label": label})
