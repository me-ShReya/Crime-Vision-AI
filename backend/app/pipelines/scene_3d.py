"""Coarse monocular 3D scene layout (heuristic, not photogrammetry).

This module converts sampled 2D detections into approximate ground-plane
positions using an assumed camera model and typical object heights. It is a
layout sketch for investigator orientation, not a measurement, reconstruction,
or source of identity. No depth network or calibrated camera is used.
"""

from __future__ import annotations

import html
import json
import math

import cv2

from ..config import settings
from .base import ModuleResult, stopwatch
from .context import PipelineContext
from .video_scan import _detect, _sample, _yolo

MODEL_NAME = "yolov8n-coco + ground-plane-heuristic"
PROVENANCE = "pretrained:ultralytics/yolov8n@8.4; heuristic:monocular-layout-v1"

LIMITATIONS = [
    "Heuristic monocular layout: no calibrated camera, no stereo, no SfM.",
    "Positions are relative to an assumed camera at 1.6 m with a 60 degree FOV.",
    "Object sizes use coarse class averages, not measured dimensions.",
    "Detections are not identities; the layout says nothing about who was present.",
    "Decision support only. Do not use as metrology or a scene-of-crime measurement.",
]

# Typical real-world heights in metres. Deliberately coarse; the output is a
# sketch, not a calibrated reconstruction.
CLASS_HEIGHT_M = {
    "person": 1.70,
    "bicycle": 1.10,
    "car": 1.50,
    "motorcycle": 1.30,
    "airplane": 3.00,
    "bus": 3.20,
    "train": 3.50,
    "truck": 3.00,
    "chair": 0.90,
    "couch": 0.85,
    "dining table": 0.75,
    "bench": 0.50,
    "laptop": 0.25,
    "suitcase": 0.60,
    "backpack": 0.45,
    "handbag": 0.35,
    "bottle": 0.25,
    "scissors": 0.15,
    "baseball bat": 0.80,
}
DEFAULT_HEIGHT_M = 1.0
CAMERA_HEIGHT_M = 1.6
HFOV_DEG = 60.0


def _estimate(det: dict, width: int, height: int) -> dict | None:
    x1, y1, x2, y2 = (float(v) for v in det["bbox"])
    box_h = max(y2 - y1, 1.0)
    box_w = max(x2 - x1, 1.0)
    if y2 <= height * 0.5:
        # The object's ground contact is at or above the assumed horizon.
        return None

    fx = width / (2.0 * math.tan(math.radians(HFOV_DEG) / 2.0))
    fy = fx
    cx, cy = width / 2.0, height / 2.0
    real_h = CLASS_HEIGHT_M.get(det["cls"].lower(), DEFAULT_HEIGHT_M)
    depth = max(real_h * fy / box_h, 0.2)
    u = (x1 + x2) / 2.0
    x_m = (u - cx) * depth / fx
    w_m = box_w * depth / fx
    d_m = min(max(w_m * 0.6, 0.15), real_h * 0.8)
    return {
        "class": det["cls"],
        "confidence": det["conf"],
        "position_m": [round(x_m, 2), 0.0, round(depth, 2)],
        "size_m": [round(w_m, 2), round(real_h, 2), round(d_m, 2)],
        "height_assumption_m": real_h,
    }


def _cluster(objects: list[dict]) -> list[dict]:
    clusters: list[dict] = []
    for item in objects:
        pos = item["position_m"]
        match = None
        for cluster in clusters:
            other = cluster["position_m"]
            if item["class"] != cluster["class"]:
                continue
            if math.hypot(pos[0] - other[0], pos[2] - other[2]) <= 1.5:
                match = cluster
                break
        if match is None:
            clusters.append(
                {
                    "class": item["class"],
                    "position_m": list(pos),
                    "size_m": list(item["size_m"]),
                    "height_assumption_m": item["height_assumption_m"],
                    "detections": 1,
                    "max_confidence": item["confidence"],
                }
            )
        else:
            for index in (0, 2):
                match["position_m"][index] = round(
                    (match["position_m"][index] + pos[index]) / 2.0, 2
                )
            match["detections"] += 1
            match["max_confidence"] = max(match["max_confidence"], item["confidence"])
    return sorted(clusters, key=lambda item: item["position_m"][2])


def _svg(objects: list[dict]) -> str:
    width, height = 900, 620
    scale = 70.0
    origin_x, origin_y = width / 2.0, 40.0
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#f7f9fc"/>',
        '<text x="20" y="28" font-family="sans-serif" font-size="16" fill="#1f3a5f">'
        'Coarse scene layout — heuristic, not a measured reconstruction</text>',
    ]
    for metre in range(1, 9):
        y = origin_y + metre * scale
        if y > height:
            break
        parts.append(
            f'<line x1="0" y1="{y:.1f}" x2="{width}" y2="{y:.1f}" '
            f'stroke="#d5dde7" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="4" y="{y - 4:.1f}" font-family="sans-serif" font-size="11" '
            f'fill="#5b6770">{metre}m</text>'
        )
    for metre in range(-5, 6):
        x = origin_x + metre * scale
        parts.append(
            f'<line x1="{x:.1f}" y1="{origin_y}" x2="{x:.1f}" y2="{height}" '
            f'stroke="#e4e9ef" stroke-width="1"/>'
        )
    parts.append(
        f'<circle cx="{origin_x:.1f}" cy="{origin_y:.1f}" r="6" fill="#1f3a5f"/>'
    )
    parts.append(
        f'<text x="{origin_x + 10:.1f}" y="{origin_y + 12:.1f}" '
        f'font-family="sans-serif" font-size="12" fill="#1f3a5f">camera</text>'
    )
    for obj in objects:
        x_m, _y, z_m = obj["position_m"]
        px = origin_x + x_m * scale
        py = origin_y + z_m * scale
        if py > height - 20:
            continue
        colour = "#b26a00" if obj["class"] in {"person", "scissors", "baseball bat"} else "#2f6f9f"
        parts.append(
            f'<rect x="{px - 9:.1f}" y="{py - 9:.1f}" width="18" height="18" rx="3" '
            f'fill="{colour}" fill-opacity="0.75" stroke="{colour}"/>'
        )
        parts.append(
            f'<text x="{px + 13:.1f}" y="{py + 4:.1f}" font-family="sans-serif" '
            f'font-size="12" fill="#1f3a5f">{html.escape(obj["class"])} '
            f'{z_m:.1f}m</text>'
        )
    parts.append(
        '<text x="20" y="610" font-family="sans-serif" font-size="11" fill="#b26a00">'
        'Decision support only — positions are estimates from a heuristic ground-plane model.'
        '</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="scene_3d",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        sampled = _sample(
            ctx.path, min(settings.video_max_frames, 8), settings.video_max_seconds
        )
        if not sampled:
            raise ValueError("no frames could be decoded from the video")
        model = _yolo()
        objects: list[dict] = []
        unestimated = 0
        for _timestamp, frame in sampled:
            height, width = frame.shape[:2]
            detections = _detect(model, frame, 640, settings.yolo_conf, "coco")
            for det in detections:
                estimated = _estimate(det, width, height)
                if estimated is None:
                    unestimated += 1
                else:
                    objects.append(estimated)

        clusters = _cluster(objects)
        payload = {
            "disclaimer": "Decision support only. Coarse layout estimate, not a measurement.",
            "source": ctx.filename,
            "coordinate_frame": "camera-ground-plane",
            "units": "metres",
            "assumptions": {
                "camera_height_m": CAMERA_HEIGHT_M,
                "horizontal_fov_deg": HFOV_DEG,
                "class_height_table": CLASS_HEIGHT_M,
                "default_height_m": DEFAULT_HEIGHT_M,
            },
            "frames_sampled": len(sampled),
            "objects": clusters,
            "unestimated_detections": unestimated,
            "object_count": len(clusters),
        }
        json_path = ctx.artifact("scene_layout.json")
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        ctx.register(result, json_path.name, "json", "Estimated object layout")

        svg_path = ctx.artifact("scene_layout.svg")
        svg_path.write_text(_svg(clusters), encoding="utf-8")
        ctx.register(result, svg_path.name, "diagram", "Top-down layout sketch")

        result.label = "COARSE_3D_LAYOUT"
        result.inputs = {"filename": ctx.filename, "frames": len(sampled)}
        result.outputs = {
            "disclaimer": payload["disclaimer"],
            "frames_sampled": len(sampled),
            "object_count": len(clusters),
            "objects": clusters,
            "object_counts": {
                item["class"]: sum(
                    1 for obj in clusters if obj["class"] == item["class"]
                )
                for item in clusters
            },
            "unestimated_detections": unestimated,
            "assumptions": payload["assumptions"],
        }
        if unestimated:
            result.warnings.append(
                f"{unestimated} detection(s) had no ground contact below the "
                "assumed horizon and were not placed."
            )

    return result
