"""Lazy pipeline registry.

Imports are deferred so that starting the API does not load torch, onnxruntime,
or whisper. The worker imports exactly the module it needs, on first use.
"""

from __future__ import annotations

from collections.abc import Callable

from .context import PipelineContext

Pipeline = Callable[[PipelineContext], object]

_MODULES = {
    "image_verify": "image_verify",
    "face_match": "face_match",
    "video_scan": "video_scan",
    "action_scan": "action_scan",
    "audio_scan": "audio_scan",
    "genetic_screen": "genetic_screen",
    "identity_match": "identity_match",
    "scene_describe": "scene_describe",
    "scene_3d": "scene_3d",
    "text_scan": "text_scan",
    "forensic_timeline": "forensic_timeline",
    "evidence_fusion": "evidence_fusion",
}


def available() -> tuple[str, ...]:
    return tuple(_MODULES)


def get_pipeline(name: str) -> Pipeline:
    if name not in _MODULES:
        raise KeyError(f"unknown module: {name}")
    module = __import__(f"{__package__}.{_MODULES[name]}", fromlist=["run"])
    return module.run
