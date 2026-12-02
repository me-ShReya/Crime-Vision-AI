"""HIrisPlex-S style pigmentation screening from 41 allele counts.

What this is: a transparent additive model over published loci, with the
direction of effect taken from the pigmentation literature and hand-set
weights. What this is not: a reimplementation of the published HIrisPlex-S
coefficients, a trained classifier, an identification, or an ancestry estimate.

The provenance string says ``heuristic`` for exactly that reason, and the UI is
required to render it in the "not a validated model" style.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import numpy as np

from .base import ModuleResult, stopwatch
from .context import PipelineContext

MODEL_NAME = "hirisplex-s-additive-heuristic"
PROVENANCE = "heuristic:hirisplex-effect-directions"

LIMITATIONS = [
    "Probabilistic pigmentation estimate from 41 loci, using hand-set effect "
    "directions rather than the published HIrisPlex-S coefficients.",
    "Not an identification, not an ancestry estimate, and not valid for real "
    "forensic casework.",
    "Externally visible characteristics are protected data in many jurisdictions.",
]

MARKERS = [
    "rs312262906", "rs11547464", "rs885479", "rs1805008", "rs1805005",
    "rs1805006", "rs1805007", "rs1805009", "rs201326893", "rs2228479",
    "rs1110400", "rs28777", "rs16891982", "rs12821256", "rs4959270",
    "rs12203592", "rs1042602", "rs1800407", "rs2402130", "rs12913832",
    "rs2378249", "rs12896399", "rs1393350", "rs683", "rs1426654",
    "rs3114908", "rs6119471", "rs10756819", "rs8051733", "rs2238289",
    "rs6497292", "rs1129038", "rs1667394", "rs1800414", "rs1470608",
    "rs1545397", "rs12441727", "rs6059655", "rs17128291", "rs3212355",
    "rs1126809",
]

MC1R = [
    "rs312262906", "rs11547464", "rs885479", "rs1805008", "rs1805005",
    "rs1805006", "rs1805007", "rs1805009", "rs201326893", "rs2228479",
    "rs1110400",
]

EYE_PANEL = [
    "rs12913832", "rs1800407", "rs12896399", "rs16891982", "rs1393350",
    "rs2378249",
]

HAIR_PANEL = MC1R + [
    "rs12821256", "rs12203592", "rs28777", "rs16891982", "rs4959270",
    "rs1042602", "rs2402130", "rs683", "rs1393350", "rs6059655",
    "rs1800407",
]

SKIN_PANEL = [
    "rs12913832", "rs16891982", "rs1426654", "rs1800414", "rs1042602",
    "rs12896399", "rs1393350", "rs2402130", "rs10756819", "rs6119471",
    "rs4959270", "rs28777", "rs683", "rs1800407", "rs2378249",
    "rs12821256", "rs12203592", "rs6059655", "rs1667394", "rs1129038",
    "rs1545397", "rs1470608", "rs3114908", "rs8051733", "rs2238289",
    "rs6497292", "rs12441727", "rs17128291", "rs3212355", "rs1126809",
    "rs885479", "rs1805005", "rs1805007", "rs1805008", "rs2228479",
]

# Copies of the light-associated allele, per locus. Hand-set from the
# direction of effect reported for each locus; magnitudes are heuristic.
LIGHT_WEIGHTS: dict[str, float] = {
    "rs12913832": 1.4,
    "rs16891982": 1.2,
    "rs1426654": 1.0,
    "rs1800414": 0.8,
    "rs1042602": 0.5,
    "rs1800407": 0.5,
    "rs1667394": 0.5,
    "rs12896399": 0.4,
    "rs2402130": 0.4,
    "rs10756819": 0.4,
    "rs28777": 0.4,
    "rs1129038": 0.4,
    "rs12821256": 0.4,
    "rs1393350": 0.3,
    "rs6119471": 0.3,
    "rs4959270": 0.3,
    "rs683": 0.3,
    "rs2378249": 0.3,
    "rs12203592": 0.3,
    "rs6059655": 0.3,
    "rs1545397": 0.3,
    "rs1470608": 0.3,
}

# Copies of a red-hair-associated MC1R variant.
RED_WEIGHTS: dict[str, float] = {
    "rs1805007": 0.9,
    "rs1805009": 0.8,
    "rs1805006": 0.8,
    "rs11547464": 0.7,
    "rs1805008": 0.6,
    "rs1110400": 0.6,
    "rs312262906": 0.9,
    "rs201326893": 0.9,
    "rs885479": 0.5,
    "rs1805005": 0.4,
    "rs2228479": 0.4,
}

EYE_CLASSES = ["blue", "intermediate", "brown"]
HAIR_CLASSES = ["blond", "red", "brown", "black"]
SKIN_CLASSES = ["very_pale", "pale", "intermediate", "dark", "dark_to_black"]

_COLUMN_ALIASES = {
    "rsid": "rsID", "rs_id": "rsID", "marker": "rsID", "snp": "rsID",
    "allele_count": "allele_count", "count": "allele_count",
    "dosage": "allele_count", "alleles": "allele_count", "value": "allele_count",
}


def _softmax(logits: dict[str, float]) -> dict[str, float]:
    values = np.array(list(logits.values()), dtype=np.float64)
    values -= values.max()
    exponentiated = np.exp(values)
    probabilities = exponentiated / exponentiated.sum()
    return {
        name: round(float(p), 4)
        for name, p in zip(logits.keys(), probabilities)
    }


def parse_csv(payload: bytes) -> tuple[dict[str, int | None], list[str]]:
    """Return (counts, warnings). Raises ValueError on unusable input."""
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV has no header row")

    rename = {
        name: _COLUMN_ALIASES.get(name.strip().lower(), name)
        for name in reader.fieldnames
    }
    if "rsID" not in rename.values() or "allele_count" not in rename.values():
        raise ValueError("CSV must have columns: rsID, allele_count")

    counts: dict[str, int | None] = {}
    warnings: list[str] = []
    for row in reader:
        normalised = {rename[k]: (v or "").strip() for k, v in row.items() if k}
        marker = normalised.get("rsID", "")
        if not marker:
            continue
        raw = normalised.get("allele_count", "")
        if raw.upper() in ("", "NA", "N/A", "NAN", "NULL", "."):
            counts[marker] = None
            continue
        try:
            value = int(float(raw))
        except ValueError as exc:
            raise ValueError(f"{marker}: allele_count {raw!r} is not an integer") from exc
        if value not in (0, 1, 2):
            raise ValueError(f"{marker}: allele_count must be 0, 1, 2, or NA")
        counts[marker] = value

    unknown = sorted(set(counts) - set(MARKERS))
    if unknown:
        warnings.append(f"Ignored {len(unknown)} marker(s) outside the panel: {', '.join(unknown[:5])}")

    missing_rows = [m for m in MARKERS if m not in counts]
    if missing_rows:
        raise ValueError(
            f"CSV is missing {len(missing_rows)} of 41 required markers: "
            f"{', '.join(missing_rows[:5])}"
        )

    return counts, warnings


def _score(panel: list[str], counts: dict[str, int | None], weights: dict[str, float]) -> tuple[float, int]:
    total = 0.0
    used = 0
    for marker in panel:
        value = counts.get(marker)
        if value is None:
            continue
        used += 1
        total += weights.get(marker, 0.0) * value
    return total, used


def _eye(counts: dict[str, int | None]) -> dict[str, float] | None:
    if counts.get("rs12913832") is None:
        return None
    light, _ = _score(EYE_PANEL, counts, LIGHT_WEIGHTS)
    return _softmax(
        {
            "blue": 2.2 * light - 1.6,
            "intermediate": 0.5 - 0.35 * abs(light - 1.1),
            "brown": -1.8 * light + 1.2,
        }
    )


def _hair(counts: dict[str, int | None]) -> dict[str, float] | None:
    if all(counts.get(m) is None for m in MC1R):
        return None
    light, _ = _score(HAIR_PANEL, counts, LIGHT_WEIGHTS)
    red, _ = _score(MC1R, counts, RED_WEIGHTS)
    return _softmax(
        {
            "blond": 1.5 * light - 1.3,
            "red": 1.6 * red - 1.8,
            "brown": 0.5,
            "black": -1.4 * light + 0.9,
        }
    )


def _skin(counts: dict[str, int | None]) -> dict[str, float] | None:
    light, used = _score(SKIN_PANEL, counts, LIGHT_WEIGHTS)
    if used < 0.8 * len(SKIN_PANEL):
        return None
    return _softmax(
        {
            "very_pale": 1.4 * light - 3.2,
            "pale": 1.0 * light - 1.6,
            "intermediate": 0.3,
            "dark": -1.0 * light + 0.6,
            "dark_to_black": -1.5 * light - 0.2,
        }
    )


def _chart(dimensions: dict[str, dict[str, float] | None], ctx: PipelineContext) -> Path | None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    available = {k: v for k, v in dimensions.items() if v}
    if not available:
        return None

    figure, axes = plt.subplots(
        len(available), 1, figsize=(7.2, 1.5 * len(available) + 0.6), dpi=110
    )
    if len(available) == 1:
        axes = [axes]

    for axis, (name, distribution) in zip(axes, available.items()):
        labels = list(distribution.keys())
        values = [distribution[k] for k in labels]
        bars = axis.barh(labels, values, color="#1f4e79")
        axis.set_xlim(0, 1)
        axis.set_title(name, fontsize=9, loc="left")
        axis.tick_params(labelsize=8)
        axis.invert_yaxis()
        for bar, value in zip(bars, values):
            axis.text(
                min(value + 0.02, 0.94), bar.get_y() + bar.get_height() / 2,
                f"{value:.2f}", va="center", fontsize=7,
            )

    figure.tight_layout()
    path = ctx.artifact("pigmentation.png")
    figure.savefig(path, bbox_inches="tight")
    plt.close(figure)
    return path


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="genetic_screen",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        payload = Path(ctx.path).read_bytes()
        counts, warnings = parse_csv(payload)

        missing = [m for m in MARKERS if counts.get(m) is None]
        eye = _eye(counts)
        hair = _hair(counts)
        skin = _skin(counts)

        if eye is None:
            warnings.append("rs12913832 is missing; eye colour not predicted.")
        if hair is None:
            warnings.append("All MC1R loci are missing; hair colour not predicted.")
        if skin is None:
            warnings.append("Fewer than 80% of skin loci present; skin colour not predicted.")

        dimensions: dict[str, dict[str, float] | None] = {
            "eye": eye, "hair": hair, "skin": skin,
        }
        tops: list[tuple[str, str, float]] = []
        for name, distribution in dimensions.items():
            if not distribution:
                continue
            best = max(distribution, key=distribution.get)
            tops.append((name, best, distribution[best]))

        if not tops:
            result.label = "INSUFFICIENT_DATA"
            result.confidence = None
        else:
            suffix = {"eye": "EYES", "hair": "HAIR", "skin": "SKIN"}
            result.label = " / ".join(
                f"{best.upper()}_{suffix[name]}" for name, best, _ in tops
            )
            result.confidence = round(float(np.mean([p for _, _, p in tops])), 4)

        chart = _chart(dimensions, ctx)
        if chart is not None:
            ctx.register(result, chart.name, "chart", "Predicted pigmentation distribution")

        result.warnings = warnings
        result.inputs = {"filename": ctx.filename, "markers_present": 41 - len(missing)}
        result.outputs = {
            "eye": eye,
            "hair": hair,
            "skin": skin,
            "missing_loci": missing,
            "panels": {
                "eye": len(EYE_PANEL),
                "hair": len(HAIR_PANEL),
                "skin": len(SKIN_PANEL),
            },
            "provenance_note": (
                "Additive scoring over published effect directions. "
                "Not the published HIrisPlex-S coefficients."
            ),
        }

    return result
