"""تشخیص استان از روی مختصات جغرافیایی (نزدیک‌ترین مرکز استان)."""
from __future__ import annotations

import math

# مراکز استان‌ها (طول و عرض جغرافیایی تقریبی)
PROVINCE_CENTERS: dict[str, tuple[float, float]] = {
    "tehran": (35.69, 51.39),
    "alborz": (35.84, 50.94),
    "east_azarbaijan": (38.08, 46.29),
    "west_azarbaijan": (37.55, 45.08),
    "ardabil": (38.25, 48.29),
    "isfahan": (32.65, 51.67),
    "ilam": (33.64, 46.42),
    "bushehr": (28.97, 50.84),
    "chaharmahal": (32.33, 50.85),
    "khorasan_razavi": (36.30, 59.60),
    "khorasan_south": (32.87, 59.22),
    "khorasan_north": (37.47, 57.33),
    "khuzestan": (31.32, 48.69),
    "zanjan": (36.67, 48.50),
    "semnan": (35.58, 53.39),
    "sistan": (29.49, 60.86),
    "fars": (29.60, 52.54),
    "qazvin": (36.27, 50.00),
    "qom": (34.64, 50.88),
    "kurdistan": (35.31, 47.00),
    "kerman": (30.28, 57.08),
    "kermanshah": (34.31, 47.07),
    "kohgiluyeh": (30.66, 51.59),
    "golestan": (36.84, 54.44),
    "gilan": (37.28, 49.62),
    "lorestan": (33.49, 48.36),
    "mazandaran": (36.57, 53.06),
    "markazi": (34.09, 49.70),
    "hormozgan": (27.18, 56.28),
    "hamedan": (34.80, 48.51),
    "yazd": (31.90, 54.37),
}


def _dist(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """فاصلهٔ تقریبی کیلومتری (Haversine)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def detect_province_by_location(lat: float, lon: float) -> str | None:
    """کلید نزدیک‌ترین استان به مختصات داده‌شده."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    best_key, best_d = None, 1e9
    for key, (clat, clon) in PROVINCE_CENTERS.items():
        d = _dist(lat, lon, clat, clon)
        if d < best_d:
            best_key, best_d = key, d
    return best_key
