"""Audio transcription plus a deterministic spectral screen.

Whisper transcribes. It does not decide whether audio is synthetic. The
synthetic-speech score below is hand-built signal processing and is labelled as
a heuristic everywhere it appears.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext

MODEL_NAME = "faster-whisper-base-int8"
PROVENANCE = "pretrained:Systran/faster-whisper-base@main"

LIMITATIONS = [
    "The synthetic-speech score is a heuristic over spectral features, not a "
    "trained detector. Treat it as a prompt for a human review, not a finding.",
    "Transcription accuracy degrades with background noise, overlap, and accents.",
    "Speaker identity is not established; diarisation is out of scope.",
]

_whisper = None


def _model():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel

        _whisper = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type=settings.whisper_compute,
            download_root=str(Path(settings.weights_dir) / "whisper"),
        )
    return _whisper


def _decode(path: Path, rate: int) -> np.ndarray:
    """Decode any container to mono float32 at ``rate`` using PyAV."""
    import av

    container = av.open(str(path))
    try:
        stream = next(s for s in container.streams if s.type == "audio")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
        chunks: list[np.ndarray] = []
        for frame in container.decode(stream):
            for converted in resampler.resample(frame):
                chunks.append(converted.to_ndarray().reshape(-1))
        for converted in resampler.resample(None):
            chunks.append(converted.to_ndarray().reshape(-1))
    finally:
        container.close()

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def _spectral_features(samples: np.ndarray, rate: int) -> dict[str, float]:
    if samples.size < rate // 2:
        return {"hf_energy_ratio": 0.0, "flatness": 0.0, "discontinuity": 0.0}

    frame_size, hop = 2048, 1024
    window = np.hanning(frame_size).astype(np.float32)
    frames = 1 + (samples.size - frame_size) // hop
    if frames < 4:
        return {"hf_energy_ratio": 0.0, "flatness": 0.0, "discontinuity": 0.0}

    # Cap the analysis at 60 s of audio: the features are stationary enough.
    max_frames = min(frames, int(60 * rate / hop))
    spectra = np.empty((max_frames, frame_size // 2 + 1), dtype=np.float32)
    for index in range(max_frames):
        start = index * hop
        segment = samples[start:start + frame_size] * window
        spectra[index] = np.abs(np.fft.rfft(segment)) ** 2

    freqs = np.fft.rfftfreq(frame_size, d=1.0 / rate)
    total = float(spectra.sum()) + 1e-12
    hf_mask = freqs >= 16000
    hf_ratio = float(spectra[:, hf_mask].sum()) / total if hf_mask.any() else 0.0

    epsilon = 1e-10
    flatness = float(
        np.mean(np.exp(np.mean(np.log(spectra + epsilon), axis=1))
                / (np.mean(spectra, axis=1) + epsilon))
    )

    # Band-energy discontinuity: how abruptly energy moves between adjacent
    # bands from frame to frame. Concatenative synthesis tends to be smoother
    # or more regular than a live microphone.
    edges = np.geomspace(80, min(16000, rate / 2), num=10)
    bands = np.zeros((spectra.shape[0], len(edges) - 1), dtype=np.float32)
    for index in range(len(edges) - 1):
        mask = (freqs >= edges[index]) & (freqs < edges[index + 1])
        if mask.any():
            bands[:, index] = spectra[:, mask].mean(axis=1)
    band_db = 10 * np.log10(bands + epsilon)
    steps = np.abs(np.diff(band_db, axis=0)).mean()
    discontinuity = float(np.clip(steps / 12.0, 0.0, 1.0))

    return {
        "hf_energy_ratio": round(hf_ratio, 5),
        "flatness": round(flatness, 4),
        "discontinuity": round(discontinuity, 4),
    }


def _suspicion(features: dict[str, float]) -> float:
    """Map features to 0..1 with hand-set, documented ranges."""
    hf = np.clip((features["hf_energy_ratio"] - 0.02) / 0.23, 0.0, 1.0)
    flat = np.clip((features["flatness"] - 0.15) / 0.45, 0.0, 1.0)
    jump = np.clip((features["discontinuity"] - 0.10) / 0.50, 0.0, 1.0)
    return float(np.clip(0.45 * hf + 0.30 * flat + 0.25 * jump, 0.0, 1.0))


def _plots(samples: np.ndarray, rate: int, ctx: PipelineContext) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    seconds = np.arange(samples.size) / rate
    figure, axes = plt.subplots(2, 1, figsize=(10, 5.2), dpi=110)

    axes[0].plot(seconds, samples, linewidth=0.3, color="#1f4e79")
    axes[0].set_title("Waveform", fontsize=9, loc="left")
    axes[0].set_xlabel("seconds", fontsize=8)
    axes[0].set_yticks([])
    axes[0].tick_params(labelsize=7)

    # Matplotlib takes log10 of zero-power bins in its default specgram path.
    # The plot is an illustrative artifact; silence there is not an error.
    with np.errstate(divide="ignore"):
        axes[1].specgram(samples, NFFT=1024, Fs=rate, noverlap=768, cmap="magma")
    axes[1].set_title("Spectrogram", fontsize=9, loc="left")
    axes[1].set_xlabel("seconds", fontsize=8)
    axes[1].set_ylabel("Hz", fontsize=8)
    axes[1].tick_params(labelsize=7)

    figure.tight_layout()
    waveform_path = ctx.artifact("signal_plots.png")
    figure.savefig(waveform_path, bbox_inches="tight")
    plt.close(figure)
    return waveform_path


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="audio_scan",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        model = _model()
        clip = f"0,{settings.audio_max_seconds}"
        language = ctx.params.get("language")
        language = language.strip().lower() if isinstance(language, str) and language.strip() else None
        translate = bool(ctx.params.get("translate"))
        segments_iter, info = model.transcribe(
            str(ctx.path),
            beam_size=1,
            vad_filter=True,
            clip_timestamps=clip,
            language=language,
            task="translate" if translate else "transcribe",
        )
        segments = [
            {
                "start": round(float(s.start), 2),
                "end": round(float(s.end), 2),
                "text": s.text.strip(),
            }
            for s in segments_iter
            if s.text.strip()
        ][:400]

        rate = 48000
        samples = _decode(ctx.path, rate)
        if samples.size == 0:
            raise ValueError("audio stream could not be decoded")
        features = _spectral_features(samples, rate)
        suspicion = _suspicion(features)

        waveform_path = _plots(samples, rate, ctx)
        ctx.register(
            result, waveform_path.name, "signal", "Waveform and spectrogram"
        )

        label = (
            "SPECTRAL_ANOMALY"
            if suspicion >= settings.spectral_anomaly_threshold
            else "TRANSCRIBED"
        )

        result.label = label
        # Deliberately null: the transcription path has no calibrated confidence.
        result.confidence = None
        result.inputs = {"filename": ctx.filename}
        result.outputs = {
            "language": info.language,
            "requested_language": language,
            "translation_to_english": translate,
            "language_probability": round(float(info.language_probability), 3),
            "duration_s": round(float(info.duration), 2),
            "analysed_s": round(min(float(info.duration), settings.audio_max_seconds), 2),
            "segments": segments,
            "transcript": " ".join(s["text"] for s in segments)[:8000],
            "synthetic_suspicion": round(clamp01(suspicion), 4),
            "spectral": features,
            "threshold": settings.spectral_anomaly_threshold,
        }
        if float(info.duration) > settings.audio_max_seconds:
            result.warnings.append(
                f"Only the first {settings.audio_max_seconds}s of "
                f"{float(info.duration):.0f}s were transcribed and screened."
            )
        if not segments:
            result.warnings.append("No speech detected in the analysed window.")

    return result
