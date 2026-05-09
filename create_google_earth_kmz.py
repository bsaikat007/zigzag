#!/usr/bin/env python3

from pathlib import Path
import zipfile
import shutil
import numpy as np
import rasterio
from rasterio.warp import transform_bounds
from PIL import Image

ROOT = Path("/home/sai/Desktop/3")
BEST = ROOT / "BEST_OUTPUT"
OUT = BEST / "GOOGLE_EARTH_FIXED"

OUT.mkdir(parents=True, exist_ok=True)


def normalize_uint8(arr):
    arr = arr.astype(np.float32)

    valid = arr[np.isfinite(arr)]
    valid = valid[valid != 0]

    if valid.size == 0:
        return np.zeros(arr.shape, dtype=np.uint8)

    lo, hi = np.percentile(valid, [2, 98])

    if hi <= lo:
        hi = lo + 1

    arr = np.clip((arr - lo) * 255.0 / (hi - lo), 0, 255)

    arr[~np.isfinite(arr)] = 0

    return arr.astype(np.uint8)


def latest_tif(words):
    files = []

    for p in ROOT.rglob("*.tif"):
        n = p.name.lower()

        if any(w in n for w in words):
            files.append(p)

    if not files:
        return None

    return max(files, key=lambda x: x.stat().st_mtime)


def create_png_from_tif(tif, out_png):
    with rasterio.open(tif) as src:

        if src.count >= 3:
            r = src.read(1)
            g = src.read(2)
            b = src.read(3)

            if r.dtype != np.uint8:
                r = normalize_uint8(r)
                g = normalize_uint8(g)
                b = normalize_uint8(b)

            rgb = np.dstack([r, g, b])

        else:
            gray = normalize_uint8(src.read(1))
            rgb = np.dstack([gray, gray, gray])

        alpha = np.where(rgb.mean(axis=2) > 2, 255, 0).astype(np.uint8)

        rgba = np.dstack([rgb, alpha])

    img = Image.fromarray(rgba, "RGBA")

    img.thumbnail((2048, 2048), Image.LANCZOS)

    img.save(out_png)

    print("✅ PNG:", out_png)


def create_kmz(tif, layer_name):

    print("\n===================================")
    print("Creating KMZ:", layer_name)
    print("===================================")

    kmz_dir = OUT / layer_name
    build = kmz_dir / "build"
    files = build / "files"

    if build.exists():
        shutil.rmtree(build)

    files.mkdir(parents=True, exist_ok=True)

    overlay_png = files / "overlay.png"

    create_png_from_tif(tif, overlay_png)

    with rasterio.open(tif) as src:

        if src.crs is None:
            print("❌ CRS missing:", tif)
            return

        west, south, east, north = transform_bounds(
            src.crs,
            "EPSG:4326",
            *src.bounds,
            densify_pts=21
        )

    print("Bounds:")
    print(west, south, east, north)

    if not (
        -180 <= west <= 180 and
        -180 <= east <= 180 and
        -90 <= south <= 90 and
        -90 <= north <= 90
    ):
        print("❌ Invalid geographic bounds")
        return

    kml = f'''<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">

<Document>

<name>{layer_name}</name>

<GroundOverlay>
<name>{layer_name}</name>

<Icon>
<href>files/overlay.png</href>
</Icon>

<LatLonBox>
<north>{north}</north>
<south>{south}</south>
<east>{east}</east>
<west>{west}</west>
<rotation>0</rotation>
</LatLonBox>

</GroundOverlay>

</Document>
</kml>
'''

    kml_path = build / "doc.kml"

    kml_path.write_text(kml, encoding="utf-8")

    kmz_path = kmz_dir / f"{layer_name}.kmz"

    if kmz_path.exists():
        kmz_path.unlink()

    with zipfile.ZipFile(kmz_path, "w", zipfile.ZIP_DEFLATED) as z:

        z.write(kml_path, "doc.kml")

        z.write(
            overlay_png,
            "files/overlay.png"
        )

    print("\n✅ KMZ CREATED:")
    print(kmz_path)


def main():

    ortho = latest_tif(["orthomosaic", "ortho"])
    dsm = latest_tif(["dsm"])
    dem = latest_tif(["dem"])
    dtm = latest_tif(["dtm"])
    hill = latest_tif(["hillshade"])
    contour = latest_tif(["contour"])

    layers = [
        ("orthomosaic", ortho),
        ("dsm", dsm),
        ("dem", dem),
        ("dtm", dtm),
        ("hillshade", hill),
        ("contour", contour),
    ]

    for name, tif in layers:

        if tif is None:
            print(f"⚠️ Missing: {name}")
            continue

        try:
            create_kmz(tif, name)

        except Exception as e:
            print(f"❌ FAILED: {name}")
            print(e)

    print("\n===================================")
    print("ALL KMZ EXPORTS COMPLETE")
    print("===================================")

    print(OUT)


if __name__ == "__main__":
    main()
