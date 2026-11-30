"""ECAPA-TDNN speaker embeddings via SpeechBrain (CPU, offline).

The upstream ``speechbrain/spkrec-ecapa-voxceleb`` checkpoint is used directly.
An earlier ONNX conversion was rejected after measurement: its embeddings were
almost orthogonal to the official model's (cosine 0.03-0.41) and unrelated
speakers scored up to 0.87, which would have produced false accepts. The
official pipeline separates the enrolled subject (leave-one-out 0.62-0.74)
from unrelated speakers (0.03-0.15) on the same clips.

The model must be present under ``weights/speaker/speechbrain_ecapa``. Run
``backend/scripts/download_speaker_checkpoint.py`` once while online. Runtime
inference is fully offline.
"""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from .config import settings

MODEL_DIR = settings.weights_dir / "speaker" / "speechbrain_ecapa"
PROVENANCE = "pretrained:speechbrain/spkrec-ecapa-voxceleb"

REQUIRED_FILES = (
    "hyperparams.yaml",
    "embedding_model.ckpt",
    "mean_var_norm_emb.ckpt",
    "classifier.ckpt",
    "label_encoder.txt",
)

_classifier = None
_lock = threading.Lock()


def available() -> bool:
    return all((MODEL_DIR / name).exists() for name in REQUIRED_FILES)


def _load():
    global _classifier
    if _classifier is not None:
        return _classifier
    if not available():
        missing = [name for name in REQUIRED_FILES if not (MODEL_DIR / name).exists()]
        raise RuntimeError(
            "speaker checkpoint is missing: "
            + ", ".join(missing)
            + ". Run backend/scripts/download_speaker_checkpoint.py while online."
        )

    # SpeechBrain 1.0 imports torchaudio and calls this removed helper. Patching
    # it is enough: every decode in this project goes through PyAV anyway.
    import torchaudio

    if not hasattr(torchaudio, "list_audio_backends"):
        torchaudio.list_audio_backends = lambda: ["soundfile"]

    from speechbrain.inference.speaker import EncoderClassifier
    from speechbrain.utils.fetching import LocalStrategy

    _classifier = EncoderClassifier.from_hparams(
        source=str(MODEL_DIR),
        savedir=str(MODEL_DIR),
        run_opts={"device": "cpu"},
        # Windows symlinks need elevated privileges; copy instead.
        local_strategy=LocalStrategy.COPY,
    )
    return _classifier


def pcm16k(path: Path) -> np.ndarray:
    """Decode any media file to mono 16 kHz float PCM."""
    import av

    chunks: list[np.ndarray] = []
    with av.open(str(path)) as container:
        streams = container.streams.audio
        if not streams:
            raise ValueError(f"no audio stream in {path.name}")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(streams[0]):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        try:
            tail = resampler.resample(None)
        except (TypeError, ValueError):
            tail = None
        if tail:
            for out in tail:
                chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError(f"audio stream is empty in {path.name}")
    audio = np.concatenate(chunks)
    if audio.size < 1600:  # 100 ms
        raise ValueError(f"audio is too short in {path.name}")
    return audio.astype(np.float32) / 32768.0


def embed_pcm(audio: np.ndarray) -> np.ndarray:
    """Return a unit-length 192-D speaker embedding."""
    import torch

    classifier = _load()
    waveform = torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
    with _lock, torch.inference_mode():
        vector = classifier.encode_batch(waveform).detach().cpu().numpy().reshape(-1)
    vector = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if norm == 0.0:
        raise ValueError("degenerate speaker embedding")
    return (vector / norm).astype(np.float32)


def embed_file(path: Path) -> np.ndarray:
    return embed_pcm(pcm16k(path))
