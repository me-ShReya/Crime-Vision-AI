"""A saved checkpoint is not authority to deploy it."""

from __future__ import annotations

import importlib
import json

video_scan = importlib.import_module("app.pipelines.video_scan")


def test_no_metrics_means_not_deployed(tmp_path, monkeypatch) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"x")
    monkeypatch.setattr(video_scan, "WEAPON_CHECKPOINT", checkpoint)
    monkeypatch.setattr(video_scan, "WEAPON_METRICS", tmp_path / "metrics.json")
    assert video_scan._weapon_gate_passed() is False


def test_failed_gate_is_not_deployed(tmp_path, monkeypatch) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"x")
    metrics = tmp_path / "metrics.json"
    metrics.write_text(json.dumps({"gate": {"passed": False}}), encoding="utf-8")
    monkeypatch.setattr(video_scan, "WEAPON_CHECKPOINT", checkpoint)
    monkeypatch.setattr(video_scan, "WEAPON_METRICS", metrics)
    assert video_scan._weapon_gate_passed() is False


def test_passed_gate_is_deployed(tmp_path, monkeypatch) -> None:
    checkpoint = tmp_path / "best.pt"
    checkpoint.write_bytes(b"x")
    metrics = tmp_path / "metrics.json"
    metrics.write_text(json.dumps({"gate": {"passed": True}}), encoding="utf-8")
    monkeypatch.setattr(video_scan, "WEAPON_CHECKPOINT", checkpoint)
    monkeypatch.setattr(video_scan, "WEAPON_METRICS", metrics)
    assert video_scan._weapon_gate_passed() is True
