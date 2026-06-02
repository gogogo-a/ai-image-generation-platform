from __future__ import annotations


ASPECT_RATIOS = {
    "1:1": (1, 1),
    "4:5": (4, 5),
    "3:4": (3, 4),
    "16:9": (16, 9),
    "9:16": (9, 16),
}
RESOLUTIONS = {"1024", "1536", "2048"}


def normalize_ratio(value: str | None) -> str:
    value = (value or "1:1").strip()
    return value if value in ASPECT_RATIOS else "1:1"


def normalize_resolution(value: str | None) -> str:
    value = str(value or "1024").strip()
    return value if value in RESOLUTIONS else "1024"


def output_size(aspect_ratio: str | None, resolution: str | None) -> str:
    ratio = normalize_ratio(aspect_ratio)
    long_side = int(normalize_resolution(resolution))
    width_ratio, height_ratio = ASPECT_RATIOS[ratio]
    if width_ratio >= height_ratio:
        width = long_side
        height = round(long_side * height_ratio / width_ratio)
    else:
        height = long_side
        width = round(long_side * width_ratio / height_ratio)
    return f"{width}x{height}"


def image_options() -> dict:
    return {
        "aspect_ratio_options": [
            {"value": key, "label": f"{key} 画幅"} for key in ASPECT_RATIOS
        ],
        "resolution_options": [
            {"value": value, "label": f"{value}px"} for value in sorted(RESOLUTIONS, key=int)
        ],
    }
