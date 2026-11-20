"""Build China-POV geo assets for the prototype (stdlib only).

Run:  python3.12 -I scripts/build_geo.py

Sources (cached under scripts/.cache/geo/):
  * Natural Earth 10m admin-0 countries, China point of view
    (Taiwan, South Tibet and Aksai Chin are part of China).
  * Aliyun DataV China provinces (includes the South China Sea nine-dash line).

Outputs:
  backend/seeds/countries.json      country dictionary seed
  backend/seeds/provinces.json      province dictionary seed (34 provincial units)
  frontend/public/geo/world-dots.json  dot-matrix world map
  frontend/public/geo/china.json       DataV GeoJSON (copied verbatim)
"""
import json
import re
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "scripts" / ".cache" / "geo"
NE_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_countries_chn.geojson"
DATAV_URL = "https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json"

BOUNDS = {"lonMin": -180, "lonMax": 180, "latMax": 78, "latMin": -56}
STEP = 1.5
MERGE_INTO_CHN = {"HKG", "MAC"}

CONTINENT_ZH = {
    "Asia": "亚洲", "Europe": "欧洲", "Africa": "非洲", "North America": "北美洲",
    "South America": "南美洲", "Oceania": "大洋洲", "Antarctica": "南极洲",
}
EXTRA_COUNTRY_ALIASES = {
    "CHN": ["中国大陆", "中华人民共和国", "China", "Mainland China"],
    "BIH": ["波士尼亚与赫塞哥维纳"],
    "USA": ["美國", "United States"],
    "GBR": ["英國", "United Kingdom"],
}
EXTRA_PROVINCE_ALIASES = {
    "710000": ["台湾", "中国台湾"],
    "810000": ["Hong Kong", "中国香港"],
    "820000": ["Macau", "Macao", "中国澳门"],
}
PROVINCE_SUFFIX = re.compile(r"(壮族自治区|回族自治区|维吾尔自治区|特别行政区|自治区|省|市)$")


def fetch(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=180) as r:
            path.write_bytes(r.read())
    return path


def dedupe(items):
    seen, out = set(), []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def build_countries(ne: dict) -> list[dict]:
    out = []
    for f in ne["features"]:
        p = f["properties"]
        iso = p["ADM0_A3"]
        if iso in MERGE_INTO_CHN:
            continue
        name_zh = "中国" if iso == "CHN" else (p.get("NAME_ZH") or p["NAME"])
        aliases = dedupe([p.get("NAME_ZH"), p.get("NAME"), p.get("NAME_LONG"), p.get("ISO_A3"), iso, name_zh]
                         + EXTRA_COUNTRY_ALIASES.get(iso, []))
        aliases = [a for a in aliases if a != "-99"]
        out.append({
            "iso3": iso, "name_zh": name_zh, "name_en": p["NAME"],
            "continent": CONTINENT_ZH.get(p.get("CONTINENT"), "其他"),
            "lon": round(p["LABEL_X"], 4), "lat": round(p["LABEL_Y"], 4),
            "pop_est": int(p.get("POP_EST") or 0), "income_grp": p.get("INCOME_GRP") or "",
            "aliases": aliases,
        })
    out.sort(key=lambda c: c["iso3"])
    return out


def build_provinces(dv: dict) -> list[dict]:
    out = []
    for f in dv["features"]:
        p = f["properties"]
        code = str(p.get("adcode", ""))
        if not re.fullmatch(r"\d{6}", code):
            continue
        name = p["name"]
        short = PROVINCE_SUFFIX.sub("", name)
        lon, lat = p.get("centroid") or p.get("center")
        out.append({
            "code": code, "name_zh": name, "short_name": short,
            "lon": round(lon, 4), "lat": round(lat, 4),
            "aliases": dedupe([name, short] + EXTRA_PROVINCE_ALIASES.get(code, [])),
        })
    out.sort(key=lambda x: x["code"])
    return out


def _in_ring(x: float, y: float, ring) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def build_dots(ne: dict) -> dict:
    polys = []  # (iso, outer, holes, bbox)
    for f in ne["features"]:
        iso = f["properties"]["ADM0_A3"]
        if iso == "ATA":
            continue
        iso = "CHN" if iso in MERGE_INTO_CHN else iso
        g = f["geometry"]
        plist = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in plist:
            outer = poly[0]
            xs = [c[0] for c in outer]
            ys = [c[1] for c in outer]
            polys.append((iso, outer, poly[1:], (min(xs), max(xs), min(ys), max(ys))))

    isos: list[str] = []
    index: dict[str, int] = {}
    dots = []
    lat = BOUNDS["latMax"]
    while lat >= BOUNDS["latMin"]:
        lon = BOUNDS["lonMin"]
        while lon <= BOUNDS["lonMax"]:
            for iso, outer, holes, (x0, x1, y0, y1) in polys:
                if x0 <= lon <= x1 and y0 <= lat <= y1 and _in_ring(lon, lat, outer) \
                        and not any(_in_ring(lon, lat, h) for h in holes):
                    if iso not in index:
                        index[iso] = len(isos)
                        isos.append(iso)
                    dots.append([round(lon, 2), round(lat, 2), index[iso]])
                    break
            lon += STEP
        lat -= STEP

    centroids = {}
    for f in ne["features"]:
        p = f["properties"]
        iso = p["ADM0_A3"]
        if iso in index and iso not in MERGE_INTO_CHN:
            centroids[iso] = [round(p["LABEL_X"], 3), round(p["LABEL_Y"], 3)]
    return {"bounds": BOUNDS, "step": STEP, "isos": isos, "dots": dots, "centroids": centroids}


def write_json(path: Path, obj, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact \
        else json.dumps(obj, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")


def main():
    ne = json.loads(fetch(NE_URL, "ne_10m_admin_0_countries_chn.geojson").read_text(encoding="utf-8"))
    dv_path = fetch(DATAV_URL, "china_100000_full.json")
    dv = json.loads(dv_path.read_text(encoding="utf-8"))

    countries = build_countries(ne)
    provinces = build_provinces(dv)
    dots = build_dots(ne)

    write_json(ROOT / "backend/seeds/countries.json", countries)
    write_json(ROOT / "backend/seeds/provinces.json", provinces)
    write_json(ROOT / "frontend/public/geo/world-dots.json", dots, compact=True)
    (ROOT / "frontend/public/geo").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dv_path, ROOT / "frontend/public/geo/china.json")
    print(f"countries={len(countries)} provinces={len(provinces)} dots={len(dots['dots'])} dot_countries={len(dots['isos'])}")


if __name__ == "__main__":
    main()
