# Inventory of supplied archives

Inspected **without extraction** on 2026-11-29. These are weapon/violence
datasets supplied for **surveillance video object identification**. They are
not suitable for the other four modules.

| File | SHA-256 (prefix) | Contents | Use |
|---|---|---|---|
| `archive (1).zip` | `22485f7c…` | 100 `fights/*.avi`, 101 `noFights/*.mpg` | Fight/no-fight **action** labels; no bounding boxes. Cannot train a detector. Possible negative footage for false-positive checks. |
| `archive (2).zip` | `0eee41c8…` | 714 images + 714 YOLO label files, 9 named classes | **Primary training source.** Boxes valid; class IDs must be repaired from filenames. |
| `archive (3).zip` | `053d1849…` | 146 knife images + VLM conversation JSON | 120 boxes recoverable from text; possible extra `Knife` data. |
| `archive.zip` | `053d1849…` | Byte-identical duplicate of `archive (3).zip` | Ignore. |
| `YouTube-GDD-main.zip` | `08c4e577…` | Repo code + 3 nested label ZIPs, no video frames | Cannot train offline without downloading YouTube videos. Not used. |

## `archive (2).zip` class map

`metadata.csv` target → filename prefix (consistent across all 714 rows):

| ID | Class |
|---|---|
| 0 | Automatic Rifle |
| 1 | Bazooka |
| 2 | Grenade Launcher |
| 3 | Handgun |
| 4 | Knife |
| 5 | Shotgun |
| 6 | SMG |
| 7 | Sniper |
| 8 | Sword |

Label files use only IDs 0–5 and are **misaligned**: 888 of 1,155 boxes are
class 0 regardless of the image's real class. Repair rule: derive the class
from the filename prefix and overwrite every box's class ID. After repair:
1,155 boxes, all in bounds, median area 0.16–0.48 — plausible detections.
The `test/test/` folder contains game screenshots and is excluded.

## Missing before training

Each archive needs a `SOURCE.json` with source URL, licence and retrieval
date. See `incoming/SOURCE_TEMPLATE.json`. Consent status for identifiable
people must be stated explicitly; if unverified, the run stays
`demo_safe: false` and its images never appear in the demo.
