"""Model validation gate: download every checkpoint, measure CPU latency, check polarity.

This is the script the blueprint calls non-negotiable. It answers four
questions before any application code depends on the answers:

1. Do all six model paths load on this machine, offline afterwards?
2. What is the measured latency on this CPU (not a vendor benchmark)?
3. Is the deepfake classifier's label order correct? Inverted labels are the
   most common silent failure in this project.
4. Do the face thresholds produce sane separations on the fixtures?

Writes ``backend/weights/model_validation.json`` and prints a table.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\validate_models.py
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
import traceback
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
WEIGHTS = BACKEND / "weights"
MEDIA = BACKEND / "fixtures" / "media"

# Keep every download inside the project so the app stays self-contained.
os.environ.setdefault("HF_HOME", str(WEIGHTS / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", str(WEIGHTS / "ultralytics"))
sys.path.insert(0, str(BACKEND))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

RESULTS: dict[str, dict] = {}
FAILURES: list[str] = []


def timed(fn, *args, **kwargs):
    started = time.perf_counter()
    value = fn(*args, **kwargs)
    return value, int((time.perf_counter() - started) * 1000)


def note(section: str, **fields) -> None:
    RESULTS.setdefault(section, {}).update(fields)


def record_failure(section: str, exc: BaseException) -> None:
    FAILURES.append(section)
    note(section, error=f"{type(exc).__name__}: {exc}")
    print(f"  !! {section} failed: {type(exc).__name__}: {exc}")
    traceback.print_exc(limit=2)


def image(name: str) -> np.ndarray:
    frame = cv2.imread(str(MEDIA / name))
    if frame is None:
        raise FileNotFoundError(MEDIA / name)
    return frame


# --- 1. face detection and embedding ---------------------------------------


def gate_face() -> None:
    print("[1/8] SCRFD + ArcFace (buffalo_l)")
    from insightface.app import FaceAnalysis

    def build():
        app = FaceAnalysis(
            name="buffalo_l",
            root=str(WEIGHTS),
            providers=["CPUExecutionProvider"],
        )
        app.prepare(ctx_id=-1, det_size=(640, 640))
        return app

    app, load_ms = timed(build)

    gan = image("gan_face.jpg")
    faces, detect_ms = timed(app.get, gan)
    if not faces:
        raise RuntimeError("no face detected in the synthetic fixture")

    largest = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
    dim = int(np.asarray(largest.embedding).shape[0])

    # Same identity, JPEG recompressed at low quality: should stay above the
    # match threshold. This is the live demo path.
    ok, buffer = cv2.imencode(".jpg", gan, [int(cv2.IMWRITE_JPEG_QUALITY), 45])
    recompressed = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    again = app.get(recompressed)
    cosine_same = None
    if again:
        a = largest.normed_embedding
        b = max(again, key=lambda f: f.det_score).normed_embedding
        cosine_same = float(np.dot(a, b))

    other = image("gan_face_b.jpg")
    other_faces = app.get(other)
    cosine_other = None
    if other_faces:
        b = max(other_faces, key=lambda f: f.det_score).normed_embedding
        cosine_other = float(np.dot(largest.normed_embedding, b))

    note(
        "face",
        faces=len(faces),
        det_score=round(float(largest.det_score), 4),
        embedding_dim=dim,
        load_ms=load_ms,
        detect_ms=detect_ms,
        cosine_same_identity=round(cosine_same, 4) if cosine_same is not None else None,
        cosine_different_identity=round(cosine_other, 4) if cosine_other is not None else None,
    )
    print(f"  faces={len(faces)} dim={dim} load={load_ms}ms detect={detect_ms}ms")
    print(f"  cosine same-identity(jpeg45)={cosine_same}")
    print(f"  cosine different-identity={cosine_other}")


# --- 2. deepfake classifier ------------------------------------------------


def gate_deepfake() -> None:
    from app.config import settings
    from app.pipelines.image_verify import _resolve_synthetic_index

    name = settings.deepfake_model
    print(f"[2/8] synthetic-image classifier ({name})")
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    cache = WEIGHTS / "hf"

    processor, proc_ms = timed(
        AutoImageProcessor.from_pretrained, name, cache_dir=str(cache)
    )
    model, load_ms = timed(
        AutoModelForImageClassification.from_pretrained, name, cache_dir=str(cache)
    )
    model.eval()
    labels = {int(k): v for k, v in model.config.id2label.items()}
    synthetic_index = _resolve_synthetic_index(labels)

    def classify(frame: np.ndarray) -> dict[str, float]:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        inputs = processor(images=rgb, return_tensors="pt")
        with torch.no_grad():
            logits = model(**inputs).logits[0]
        probs = torch.softmax(logits, dim=-1).tolist()
        return {
            "synthetic": round(float(probs[synthetic_index]), 4),
            "raw": {labels[i]: round(float(p), 4) for i, p in enumerate(probs)},
        }

    synthetic = {name_: classify(image(name_)) for name_ in ("gan_face.jpg", "gan_face_b.jpg")}
    genuine = {name_: classify(image(name_)) for name_ in ("real_photo.jpg", "carpark_a.jpg")}

    # The gate asserts the property the demo depends on: every synthetic
    # fixture is flagged and no genuine photograph is. A single miss is a
    # failure, not a note.
    misses = [
        filename
        for filename, score in synthetic.items()
        if score["synthetic"] < settings.deepfake_threshold
    ]
    false_positives = [
        filename
        for filename, score in genuine.items()
        if score["synthetic"] >= settings.deepfake_inconclusive
    ]

    note(
        "deepfake",
        model=name,
        labels=labels,
        synthetic_index=synthetic_index,
        synthetic=synthetic,
        genuine=genuine,
        thresholds={
            "synthetic": settings.deepfake_threshold,
            "inconclusive": settings.deepfake_inconclusive,
        },
        misses=misses,
        false_positives=false_positives,
        load_ms=load_ms,
        processor_ms=proc_ms,
    )
    print(f"  labels={labels} synthetic_index={synthetic_index}")
    for filename, score in synthetic.items():
        print(f"  {filename:<16} synthetic -> {score['synthetic']}")
    for filename, score in genuine.items():
        print(f"  {filename:<16} genuine   -> {score['synthetic']}")
    if misses:
        raise RuntimeError(f"synthetic fixture(s) not flagged: {misses}")
    if false_positives:
        raise RuntimeError(f"genuine photograph(s) flagged: {false_positives}")



# --- 3. object detection ---------------------------------------------------


def gate_yolo() -> None:
    print("[3/8] YOLOv8n (ultralytics)")
    from ultralytics import YOLO

    weights = WEIGHTS / "yolov8n.pt"
    model, load_ms = timed(YOLO, str(weights))
    frame = image("carpark_a.jpg")
    results, infer_ms = timed(model.predict, frame, imgsz=640, conf=0.25, verbose=False)
    boxes = results[0].boxes
    names = results[0].names
    detections = [
        {
            "cls": names[int(cls)],
            "conf": round(float(conf), 4),
            "bbox": [round(float(v), 1) for v in xyxy],
        }
        for cls, conf, xyxy in zip(
            boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist()
        )
    ]
    note(
        "yolo",
        load_ms=load_ms,
        infer_ms=infer_ms,
        detections=detections[:10],
        detection_count=len(detections),
    )
    print(f"  load={load_ms}ms infer={infer_ms}ms detections={len(detections)}")
    for d in detections[:5]:
        print(f"    {d['cls']:<12} {d['conf']:.2f}")


# --- 4. transcription ------------------------------------------------------


def gate_whisper() -> None:
    print("[4/8] faster-whisper base int8")
    from faster_whisper import WhisperModel

    model, load_ms = timed(
        WhisperModel,
        "base",
        device="cpu",
        compute_type="int8",
        download_root=str(WEIGHTS / "whisper"),
    )
    audio = MEDIA / "interview.wav"
    started = time.perf_counter()
    segments, info = model.transcribe(str(audio), beam_size=1, vad_filter=True)
    segments = list(segments)  # generator: transcription happens here
    transcribe_ms = int((time.perf_counter() - started) * 1000)
    text = " ".join(s.text.strip() for s in segments)

    duration = float(info.duration)
    note(
        "whisper",
        load_ms=load_ms,
        transcribe_ms=transcribe_ms,
        language=info.language,
        language_probability=round(float(info.language_probability), 3),
        duration_s=round(duration, 2),
        segment_count=len(segments),
        text=text[:400],
    )
    print(f"  load={load_ms}ms language={info.language} segments={len(segments)}")
    print(f"  duration={duration:.1f}s  text={text[:160]!r}")


# --- 5. speaker embedding (opt-in identity) --------------------------------


def gate_speaker() -> None:
    print("[5/8] SpeechBrain ECAPA speaker embedding")
    from app import speaker

    if not speaker.available():
        from huggingface_hub import hf_hub_download

        speaker.MODEL_DIR.mkdir(parents=True, exist_ok=True)
        for name in speaker.REQUIRED_FILES:
            hf_hub_download(
                "speechbrain/spkrec-ecapa-voxceleb",
                name,
                local_dir=str(speaker.MODEL_DIR),
            )
    vector, embed_ms = timed(speaker.embed_file, MEDIA / "interview.wav")
    note(
        "speaker",
        embed_ms=embed_ms,
        dim=int(vector.shape[0]),
        model=speaker.PROVENANCE,
    )
    print(f"  dim={vector.shape[0]} embed_ms={embed_ms}")


# --- 6. genetic screen input ----------------------------------------------


def gate_genetics() -> None:
    print("[6/8] HIrisPlex-S input parsing")
    import csv

    path = BACKEND / "fixtures" / "dna" / "profile_light.csv"
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    missing = [r["rsID"] for r in rows if r.get("allele_count") in (None, "")]
    note("genetics", markers=len(rows), missing=missing, path=path.name)
    print(f"  markers={len(rows)} missing={missing}")


# --- 7. local caption model -------------------------------------------------


def gate_caption() -> None:
    print("[7/8] BLIP local scene captioner")
    from huggingface_hub import snapshot_download
    from PIL import Image
    from app.config import settings
    from app.pipelines.local_models import caption_image

    snapshot_download(
        settings.caption_model,
        cache_dir=str(WEIGHTS / "hf"),
        allow_patterns=[
            "config.json", "preprocessor_config.json", "pytorch_model.bin",
            "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt",
        ],
        tqdm_class=None,
    )
    rgb = Image.open(MEDIA / "carpark_a.jpg").convert("RGB")
    caption, latency_ms = timed(caption_image, rgb, "A surveillance frame showing")
    if not caption:
        raise RuntimeError("caption model returned an empty description")
    note("caption", model=settings.caption_model, caption=caption[:240], latency_ms=latency_ms)
    print(f"  caption={caption[:120]!r} latency={latency_ms}ms")


# --- 8. local chat model ----------------------------------------------------


def gate_chat() -> None:
    print("[8/8] Qwen local grounded chat")
    from huggingface_hub import snapshot_download
    from app.config import settings
    from app.pipelines.local_models import chat_complete

    snapshot_download(
        settings.chat_model,
        cache_dir=str(WEIGHTS / "hf"),
        allow_patterns=[
            "config.json", "generation_config.json", "model.safetensors",
            "tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt",
        ],
        tqdm_class=None,
    )
    answer, latency_ms = timed(
        chat_complete,
        "What was observed?",
        "evidence 1 video_scan: person detected at 2.0s; no weapon detected.",
    )
    if not answer:
        raise RuntimeError("chat model returned an empty answer")
    note(
        "chat",
        model=settings.chat_model,
        answer=answer[:300],
        latency_ms=latency_ms,
        offline=True,
    )
    print(f"  answer={answer[:120]!r} latency={latency_ms}ms")


def main() -> int:
    WEIGHTS.mkdir(parents=True, exist_ok=True)

    print("=" * 68)
    print("Crime Vision AI — Day 0 model gate")
    print(f"Python {platform.python_version()} on {platform.machine()}")
    print("=" * 68)

    for name, fn in (
        ("face", gate_face),
        ("deepfake", gate_deepfake),
        ("yolo", gate_yolo),
        ("whisper", gate_whisper),
        ("speaker", gate_speaker),
        ("genetics", gate_genetics),
        ("caption", gate_caption),
        ("chat", gate_chat),
    ):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            record_failure(name, exc)
        print()

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "failures": FAILURES,
        "results": RESULTS,
    }
    out = WEIGHTS / "model_validation.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("=" * 68)
    print(f"failures: {FAILURES or 'none'}")
    print(f"report:   {out}")
    print("=" * 68)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
