"""Genetic screen: CSV parsing, missing-value handling, and the two extremes.

The module is a transparent additive heuristic, not the published HIrisPlex-S
coefficients. These tests pin the behaviour that claim depends on: it reads
allele counts, refuses incomplete files instead of guessing, reports loci it
could not read, and separates a light profile from a dark one. No model is
loaded, so this runs in milliseconds.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.pipelines import genetic_screen
from app.pipelines.context import PipelineContext

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "dna"


def context(path: Path, tmp_path: Path) -> PipelineContext:
    return PipelineContext(
        evidence_id=1,
        case_id=1,
        module="genetic_screen",
        path=path,
        filename=path.name,
        mime="text/csv",
        modality="DNA",
        artifact_dir=tmp_path,
    )


def write_csv(path: Path, rows: list[tuple[str, str]]) -> Path:
    body = "\n".join(f"{marker},{value}" for marker, value in rows)
    path.write_text(f"rsID,allele_count\n{body}\n", encoding="utf-8")
    return path


def test_light_profile_leans_blue_and_pale(tmp_path) -> None:
    result = genetic_screen.run(context(FIXTURES / "profile_light.csv", tmp_path))
    assert "BLUE_EYES" in result.label
    assert result.outputs["eye"]["blue"] > result.outputs["eye"]["brown"]
    assert result.confidence is not None and 0.0 < result.confidence <= 1.0


def test_dark_profile_leans_brown(tmp_path) -> None:
    result = genetic_screen.run(context(FIXTURES / "profile_dark.csv", tmp_path))
    assert result.outputs["eye"]["brown"] > result.outputs["eye"]["blue"]
    assert "BLUE_EYES" not in result.label


def test_light_and_dark_disagree(tmp_path) -> None:
    light = genetic_screen.run(context(FIXTURES / "profile_light.csv", tmp_path))
    dark = genetic_screen.run(context(FIXTURES / "profile_dark.csv", tmp_path))
    assert light.label != dark.label


def test_all_41_markers_are_read(tmp_path) -> None:
    result = genetic_screen.run(context(FIXTURES / "profile_light.csv", tmp_path))
    assert result.outputs["missing_loci"] == []
    assert result.inputs["markers_present"] == 41


def test_na_values_are_reported_not_imputed(tmp_path) -> None:
    rows = [(marker, "NA") for marker in genetic_screen.MARKERS]
    rows = [(m, "1" if v == "NA" and m != "rs12913832" else v) for m, v in rows]
    path = write_csv(tmp_path / "one_na.csv", rows)
    result = genetic_screen.run(context(path, tmp_path))
    assert result.outputs["missing_loci"] == ["rs12913832"]
    # rs12913832 is the gate for eye colour, so that dimension must be dropped.
    assert result.outputs["eye"] is None
    assert any("eye colour" in warning.lower() for warning in result.warnings)


def test_incomplete_panel_is_refused(tmp_path) -> None:
    path = write_csv(tmp_path / "short.csv", [("rs12913832", "0"), ("rs16891982", "2")])
    with pytest.raises(ValueError, match="missing"):
        genetic_screen.run(context(path, tmp_path))


def test_header_only_file_is_refused(tmp_path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("rsID,allele_count\n", encoding="utf-8")
    with pytest.raises(ValueError):
        genetic_screen.run(context(path, tmp_path))


def test_out_of_range_allele_count_is_refused(tmp_path) -> None:
    rows = [(marker, "1") for marker in genetic_screen.MARKERS]
    rows[0] = (rows[0][0], "7")
    path = write_csv(tmp_path / "bad_count.csv", rows)
    with pytest.raises(ValueError, match="0, 1, 2"):
        genetic_screen.run(context(path, tmp_path))


def test_provenance_is_declared_as_heuristic(tmp_path) -> None:
    result = genetic_screen.run(context(FIXTURES / "profile_light.csv", tmp_path))
    assert result.provenance.startswith("heuristic")
    # The disclaimer must name what was *not* used, not merely say "heuristic".
    assert any(
        "rather than the published" in line.lower() for line in result.limitations
    )


def test_result_carries_limitations(tmp_path) -> None:
    for name in ("profile_light.csv", "profile_dark.csv"):
        result = genetic_screen.run(context(FIXTURES / name, tmp_path))
        assert result.limitations, f"{name} returned no limitations"
