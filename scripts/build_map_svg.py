"""سازندهٔ docs/map.js — مسیرهای SVG نقشهٔ واقعی استان‌های ایران از GeoJSON.

    python scripts/build_map_svg.py
    (ورودی: mapdata/iran.geojson — مرزها © OpenStreetMap / ODbL)
"""
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "..", "mapdata", "iran.geojson")
OUT = os.path.join(ROOT, "docs", "map.js")

NAME_EN_TO_KEY = {
    "Tehran": "tehran", "Alborz": "alborz", "East Azerbaijan": "east_azarbaijan",
    "West Azerbaijan": "west_azarbaijan", "Ardabil": "ardabil", "Isfahan": "isfahan",
    "Ilam": "ilam", "Bushehr": "bushehr",
    "Chaharmahal and Bakhtiari": "chaharmahal", "Razavi Khorasan": "khorasan_razavi",
    "South Khorasan": "khorasan_south", "North Khorasan": "khorasan_north",
    "Khuzestan": "khuzestan", "Zanjan": "zanjan", "Semnan": "semnan",
    "Sistan and Baluchestan": "sistan", "Fars": "fars", "Qazvin": "qazvin",
    "Qom": "qom", "Kurdistan": "kurdistan", "Kerman": "kerman",
    "Kermanshah": "kermanshah", "Kohgiluyeh and Boyer-Ahmad": "kohgiluyeh",
    "Golestan": "golestan", "Gilan": "gilan", "Lorestan": "lorestan",
    "Mazandaran": "mazandaran", "Markazi": "markazi", "Hormozgan": "hormozgan",
    "Hamadan": "hamedan", "Yazd": "yazd",
}

XSCALE = math.cos(math.radians(35))  # تصحیح اعوجاج عرض جغرافیایی
MAX_RINGS = {"hormozgan": 5, "khuzestan": 4, "bushehr": 3, "mazandaran": 2}


def ring_area(ring: list) -> float:
    a = 0.0
    for i in range(len(ring) - 1):
        a += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return abs(a) / 2


def simplify_ring(ring: list, keep: int = 130) -> list:
    """رقیق‌سازی حلقهٔ بسته — هر n-امین نقطه + نگه‌داشتن گوشه‌های تند."""
    pts = ring[:-1] if ring[0] == ring[-1] else ring[:]
    if len(pts) <= keep:
        return pts
    step = max(1, len(pts) // keep)
    out = pts[::step]
    if out[0] != pts[0]:
        out.insert(0, pts[0])
    return out


def main() -> None:
    data = json.load(open(SRC, encoding="utf-8"))
    paths: dict[str, str] = {}
    xs, ys = [], []

    for f in data["features"]:
        p = f["properties"]
        key = NAME_EN_TO_KEY.get(p.get("name:en") or p.get("name_en") or "")
        if not key:
            print("!! unmapped:", p.get("name:en"), p.get("name"))
            continue
        geom = f["geometry"]
        polys = geom["coordinates"]  # MultiPolygon: [ring...][points]
        rings = []
        for poly in polys:
            outer = poly[0]
            rings.append(outer)
        rings.sort(key=ring_area, reverse=True)
        keep = rings[: MAX_RINGS.get(key, 1)]
        segs = []
        for ring in keep:
            pts = [(round(lon * XSCALE, 2), round(-lat, 2)) for lon, lat in ring]
            pts = simplify_ring(pts, 130)
            if len(pts) < 4:
                continue
            d = "M" + " ".join(f"{x},{y}" for x, y in pts) + "Z"
            segs.append(d)
            xs.extend(x for x, _ in pts)
            ys.extend(y for _, y in pts)
        paths[key] = " ".join(segs)

    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    vb = f"{minx} {miny} {round(maxx - minx, 1)} {round(maxy - miny, 1)}"
    total = sum(len(v) for v in paths.values())
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("// تولیدشده از GeoJSON مرزهای ایران — © OpenStreetMap (ODbL)\n")
        fh.write(f"window.IRAN_VIEWBOX = '{vb}';\n")
        fh.write("window.IRAN_PATHS = {\n")
        for k, v in paths.items():
            fh.write(f"  {k}: '{v}',\n")
        fh.write("};\n")
    print(f"docs/map.js: {len(paths)} استان، {total // 1024}KB مسیر، viewBox={vb}")


if __name__ == "__main__":
    main()
