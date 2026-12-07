from pathlib import Path

CACHE_DIR = Path(__file__).parent / "cache"

PRESETS = {
    "fayoum_center": {
        "center": (29.3084, 30.8428),
        "dist_m": 2000,
        "network_type": "drive",
    },
}

DEFAULT_PRESET = "fayoum_center"
