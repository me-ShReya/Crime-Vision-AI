"""Build the demo fixtures.

Every image here is either machine-generated (StyleGAN faces) or a photograph
containing no human face (cats, car parks). The speech fixture is synthesised by
the Windows SAPI voice. Nothing in ``fixtures/media`` is a real person.

Run from anywhere:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\make_fixtures.py
"""

from __future__ import annotations

import csv
import subprocess
import sys
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MEDIA = BACKEND / "fixtures" / "media"
DNA = BACKEND / "fixtures" / "dna"

# The DNA fixtures are generated from the scorer's own weight table so the two
# cannot drift apart.
sys.path.insert(0, str(BACKEND))
from app.pipelines.genetic_screen import LIGHT_WEIGHTS  # noqa: E402

# Wikimedia blocks browser-spoofing user agents; a descriptive one is required.
UA = {"User-Agent": "CrimeVisionAI-fixtures/0.1"}

COMMONS = "https://upload.wikimedia.org/wikipedia/commons"

# 41 HIrisPlex-S markers, in the order published by the Erasmus MC webtool.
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

# Fabricated genotypes. Not a real person.
#
# The CSV convention, which the module documents, is that ``allele_count`` is
# the number of copies of the *light-associated* allele at that locus. These
# two profiles are generated from that convention rather than typed by hand, so
# the fixture and the scorer cannot drift apart: the light profile carries two
# copies of every light-associated allele the scorer weights, and the dark
# profile carries none.
def _profile(light_copies: int) -> dict[str, int]:
    return {
        marker: light_copies if marker in LIGHT_WEIGHTS else 0
        for marker in MARKERS
    }


PROFILE_LIGHT = _profile(2)
PROFILE_DARK = _profile(0)

IMAGES = {
    # Two StyleGAN portraits, each visually verified as machine-generated
    # before being adopted (1024x1024, no photographic grain, no real identity).
    #
    # Do not substitute files by name: several Commons files titled "Man 2.jpg",
    # "Boy 1.jpg" and "This Person Does Not Exist example.jpg" are categorised as
    # GAN output but are in fact photographs of real people. They were rejected.
    "gan_face.jpg": f"{COMMONS}/1/1f/Woman_1.jpg",
    "gan_face_b.jpg": f"{COMMONS}/a/a5/GAN_deepfake_white_girl.jpg",
    # Real photograph, no human face.
    "real_photo.jpg": f"{COMMONS}/3/3a/Cat03.jpg",
    # Car parks: the surveillance fixture, deliberately free of faces.
    "carpark_a.jpg": f"{COMMONS}/4/44/NCP_Parking_Brewer_Street_London.JPG",
    "carpark_b.jpg": f"{COMMONS}/c/c3/Abandoned_car_in_Marine_Park_%2810852p%29.jpg",
}

SPEECH = (
    "At approximately twenty two hundred hours I observed a dark sedan parked "
    "outside the north entrance of the building. The driver remained in the "
    "vehicle for several minutes before walking towards the lobby. I did not "
    "see the registration plate clearly because of the rain."
)


def download(url: str, target: Path, min_bytes: int = 20_000) -> bool:
    if target.exists() and target.stat().st_size >= min_bytes:
        print(f"  exists  {target.name} ({target.stat().st_size // 1024} KB)")
        return True
    try:
        request = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = response.read()
    except Exception as exc:  # noqa: BLE001
        print(f"  FAILED  {target.name}: {exc}")
        return False
    if len(payload) < min_bytes:
        print(f"  FAILED  {target.name}: only {len(payload)} bytes")
        return False
    target.write_bytes(payload)
    print(f"  saved   {target.name} ({len(payload) // 1024} KB)")
    return True


def write_csv(path: Path, profile: dict[str, int], note: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rsID", "allele_count"])
        for marker in MARKERS:
            writer.writerow([marker, profile.get(marker, "NA")])
    print(f"  wrote   {path.name}  ({note})")


def make_speech(target: Path) -> bool:
    if target.exists() and target.stat().st_size > 20_000:
        print(f"  exists  {target.name}")
        return True
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = -1; "
        f"$s.SetOutputToWaveFile('{target.as_posix()}'); "
        f"$s.Speak('{SPEECH}'); "
        "$s.Dispose()"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            check=True, capture_output=True, timeout=180,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"  FAILED  speech synthesis: {exc}")
        return False
    if not target.exists():
        print("  FAILED  speech synthesis produced no file")
        return False
    print(f"  saved   {target.name} ({target.stat().st_size // 1024} KB)")
    return True


def _letterbox(frame, width: int, height: int):
    import cv2
    import numpy as np

    source_h, source_w = frame.shape[:2]
    scale = max(width / source_w, height / source_h)
    resized = cv2.resize(
        frame, (int(source_w * scale + 0.5), int(source_h * scale + 0.5)),
        interpolation=cv2.INTER_AREA,
    )
    top = max(0, (resized.shape[0] - height) // 2)
    left = max(0, (resized.shape[1] - width) // 2)
    return np.ascontiguousarray(resized[top:top + height, left:left + width])


def make_video(target: Path) -> bool:
    """A slow pan across three still frames, written as a real MP4.

    No tracking is implied by this fixture; it exists so the sampling path runs
    on a genuine container rather than a stack of images.
    """
    if target.exists() and target.stat().st_size > 200_000:
        print(f"  exists  {target.name} ({target.stat().st_size // 1024} KB)")
        return True

    import cv2

    sources = [MEDIA / name for name in ("carpark_a.jpg", "carpark_b.jpg", "real_photo.jpg")]
    frames = [cv2.imread(str(p)) for p in sources if p.exists()]
    frames = [f for f in frames if f is not None]
    if not frames:
        print("  FAILED  video: no source images")
        return False

    width, height, fps = 1280, 720, 20
    writer = cv2.VideoWriter(
        str(target), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
    )
    if not writer.isOpened():
        print("  FAILED  video: writer could not open")
        return False

    per_image = 3 * fps  # 3 seconds per still
    for frame in frames:
        canvas = _letterbox(frame, width, height)
        for index in range(per_image):
            # 1.00 -> 1.12 slow zoom, gives the sampler varied crops.
            zoom = 1.0 + 0.12 * (index / per_image)
            matrix = cv2.getRotationMatrix2D((width / 2, height / 2), 0, zoom)
            writer.write(cv2.warpAffine(canvas, matrix, (width, height)))
    writer.release()

    size = target.stat().st_size if target.exists() else 0
    if size < 10_000:
        print("  FAILED  video: output too small")
        return False
    print(f"  saved   {target.name} ({size // 1024} KB)")
    return True


def make_variant(source: Path, target: Path) -> bool:
    """A re-encoded copy of a synthetic portrait.

    Different bytes, same identity. Used by the demo to show a genuine MATCH
    without shipping a duplicate hash (which the schema rejects).
    """
    if target.exists() and target.stat().st_size > 20_000:
        print(f"  exists  {target.name}")
        return True

    import cv2

    frame = cv2.imread(str(source))
    if frame is None:
        print(f"  FAILED  variant: cannot read {source.name}")
        return False
    height, width = frame.shape[:2]
    scaled = cv2.resize(frame, (int(width * 0.72), int(height * 0.72)), interpolation=cv2.INTER_AREA)
    ok, buffer = cv2.imencode(".jpg", scaled, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
    if not ok:
        print("  FAILED  variant: encode failed")
        return False
    target.write_bytes(buffer.tobytes())
    print(f"  saved   {target.name} ({target.stat().st_size // 1024} KB)")
    return True


def main() -> int:
    MEDIA.mkdir(parents=True, exist_ok=True)
    DNA.mkdir(parents=True, exist_ok=True)

    print("images")
    for name, url in IMAGES.items():
        download(url, MEDIA / name)

    print("variant")
    make_variant(MEDIA / "gan_face.jpg", MEDIA / "gan_face_variant.jpg")

    print("video")
    make_video(MEDIA / "lobby.mp4")

    print("audio")
    make_speech(MEDIA / "interview.wav")

    print("dna")
    write_csv(DNA / "profile_light.csv", PROFILE_LIGHT, "synthetic, light pigmentation")
    write_csv(DNA / "profile_dark.csv", PROFILE_DARK, "synthetic, dark pigmentation")

    print("\nfixtures ready in", MEDIA.parent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
