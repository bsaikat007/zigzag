#!/usr/bin/env python3
from pathlib import Path
import shutil, zipfile
import numpy as np
import cv2
import rasterio
from rasterio.warp import transform_bounds
from rasterio.enums import Resampling
from PIL import Image, ImageDraw
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("/home/sai/Desktop/3")
BEST = ROOT / "BEST_OUTPUT"
FINAL = BEST / "FINAL_ALL_EXPORTS"

GEOTIFF = FINAL / "GEOTIFF"
JPEG = FINAL / "JPEG"
PNG = FINAL / "PNG"
KMZ = FINAL / "KMZ"
CONTOUR = FINAL / "CONTOUR"
HILLSHADE = FINAL / "HILLSHADE"

for d in [BEST, FINAL, GEOTIFF, JPEG, PNG, KMZ, CONTOUR, HILLSHADE]:
    d.mkdir(parents=True, exist_ok=True)


def latest_tif(words, exclude=None):
    exclude = exclude or []
    files = []
    for p in ROOT.rglob("*.tif"):
        n = p.name.lower()
        if any(e in n for e in exclude):
            continue
        if any(w in n for w in words):
            files.append(p)
    return max(files, key=lambda x: x.stat().st_mtime) if files else None


def normalize_uint8(arr):
    arr = arr.astype(np.float32)
    valid = arr[np.isfinite(arr)]
    valid = valid[valid != 0]
    if valid.size == 0:
        return np.zeros(arr.shape, dtype=np.uint8)
    lo, hi = np.percentile(valid, [2, 98])
    if hi <= lo:
        hi = lo + 1
    out = np.clip((arr - lo) * 255.0 / (hi - lo), 0, 255)
    out[~np.isfinite(out)] = 0
    return out.astype(np.uint8)


def read_display_rgba(tif):
    with rasterio.open(tif) as src:
        if src.count >= 3:
            arr = src.read([1, 2, 3])
            arr = np.transpose(arr, (1, 2, 0))
            if arr.dtype != np.uint8:
                out = np.dstack([
                    normalize_uint8(arr[:, :, 0]),
                    normalize_uint8(arr[:, :, 1]),
                    normalize_uint8(arr[:, :, 2])
                ])
            else:
                out = arr.astype(np.uint8)
            alpha = np.where(out.mean(axis=2) > 3, 255, 0).astype(np.uint8)
            return np.dstack([out, alpha])
        else:
            band = src.read(1)
            gray = normalize_uint8(band)
            alpha = np.where(gray > 0, 255, 0).astype(np.uint8)
            return np.dstack([gray, gray, gray, alpha])


def repair_ortho_seams(src_tif):
    out_tif = BEST / "csidmapper_orthomosaic_POLISHED_utm.tif"
    out_jpg = BEST / "csidmapper_orthomosaic_POLISHED_preview.jpg"

    with rasterio.open(src_tif) as src:
        data = src.read()
        profile = src.profile.copy()

    if data.shape[0] < 3:
        return src_tif

    rgb = np.transpose(data[:3], (1, 2, 0))

    if rgb.dtype != np.uint8:
        rgb = np.dstack([
            normalize_uint8(rgb[:, :, 0]),
            normalize_uint8(rgb[:, :, 1]),
            normalize_uint8(rgb[:, :, 2])
        ])

    if data.shape[0] >= 4:
        alpha = data[3].astype(np.uint8)
    else:
        alpha = np.where(rgb.mean(axis=2) > 3, 255, 0).astype(np.uint8)

    valid = alpha > 0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    edges_raw = cv2.Canny(gray, 40, 100)
    edges_blur = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 100)
    seam = cv2.absdiff(edges_raw, edges_blur)

    kernel = np.ones((3, 3), np.uint8)
    seam = cv2.dilate(seam, kernel, iterations=1)
    seam = cv2.medianBlur(seam, 5)

    strong = cv2.Canny(gray, 120, 220)
    strong = cv2.dilate(strong, kernel, iterations=1)

    repair = (seam > 0) & (strong == 0) & valid
    repair = repair.astype(np.uint8) * 255

    smooth1 = cv2.bilateralFilter(rgb, 7, 35, 7)
    smooth2 = cv2.edgePreservingFilter(rgb, flags=1, sigma_s=18, sigma_r=0.08)
    mixed = cv2.addWeighted(smooth1, 0.55, smooth2, 0.45, 0)

    fixed = rgb.copy()
    fixed[repair > 0] = mixed[repair > 0]

    soft = cv2.bilateralFilter(fixed, 5, 18, 5)
    fixed = cv2.addWeighted(fixed, 1.18, soft, -0.18, 0)
    fixed = np.clip(fixed, 0, 255).astype(np.uint8)
    fixed[~valid] = 0

    rgba = np.dstack([fixed, alpha])

    profile.update(count=4, dtype="uint8", nodata=None, compress="lzw")

    with rasterio.open(out_tif, "w", **profile) as dst:
        for i in range(4):
            dst.write(rgba[:, :, i], i + 1)

    cv2.imwrite(str(out_jpg), cv2.cvtColor(fixed, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 98])

    print("✅ Polished ortho:", out_tif)
    return out_tif


def save_png_jpg(tif, name):
    rgba = read_display_rgba(tif)
    img = Image.fromarray(rgba, "RGBA")

    png_path = PNG / f"{name}.png"
    jpg_path = JPEG / f"{name}.jpg"

    img.save(png_path)

    white = Image.new("RGB", img.size, "white")
    white.paste(img, mask=img.split()[3])
    white.save(jpg_path, "JPEG", quality=95)

    print("✅ PNG:", png_path)
    print("✅ JPG:", jpg_path)


def make_kmz(tif, name):
    kmz_path = KMZ / f"{name}.kmz"
    build = KMZ / f"{name}_build"
    files = build / "files"

    if build.exists():
        shutil.rmtree(build)
    files.mkdir(parents=True, exist_ok=True)

    with rasterio.open(tif) as src:
        if src.crs is None:
            print("⚠️ KMZ skipped, CRS missing:", tif)
            return

        west, south, east, north = transform_bounds(
            src.crs, "EPSG:4326", *src.bounds, densify_pts=21
        )

    if not (-90 <= south <= 90 and -90 <= north <= 90 and -180 <= west <= 180 and -180 <= east <= 180):
        print("⚠️ KMZ skipped, invalid bounds:", tif)
        return

    rgba = read_display_rgba(tif)
    img = Image.fromarray(rgba, "RGBA")
    img.thumbnail((2048, 2048), Image.LANCZOS)

    overlay = files / "overlay.png"
    img.save(overlay)

    kml = build / "doc.kml"
    kml.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
<name>{name}</name>
<GroundOverlay>
<name>{name}</name>
<Icon><href>files/overlay.png</href></Icon>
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
""", encoding="utf-8")

    if kmz_path.exists():
        kmz_path.unlink()

    with zipfile.ZipFile(kmz_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(kml, "doc.kml")
        z.write(overlay, "files/overlay.png")

    print("✅ KMZ:", kmz_path)


def copy_geotiff(tif, name):
    out = GEOTIFF / f"{name}.tif"
    shutil.copy2(tif, out)
    print("✅ GeoTIFF:", out)


def create_hillshade(elev_tif):
    out_tif = HILLSHADE / "csidmapper_hillshade.tif"

    with rasterio.open(elev_tif) as src:
        elev = src.read(1).astype(np.float32)
        profile = src.profile.copy()
        transform = src.transform

    nodata = ~np.isfinite(elev)
    elev[nodata] = np.nanmedian(elev[~nodata])

    xres = abs(transform.a)
    yres = abs(transform.e)

    dy, dx = np.gradient(elev, yres, xres)

    azimuth = np.deg2rad(315)
    altitude = np.deg2rad(45)

    slope = np.pi / 2 - np.arctan(np.sqrt(dx * dx + dy * dy))
    aspect = np.arctan2(-dx, dy)

    shaded = (
        np.sin(altitude) * np.sin(slope)
        + np.cos(altitude) * np.cos(slope) * np.cos(azimuth - aspect)
    )

    shaded = np.clip(shaded, 0, 1)
    hill = (shaded * 255).astype(np.uint8)
    hill[nodata] = 0

    profile.update(dtype="uint8", count=1, nodata=0, compress="lzw")

    with rasterio.open(out_tif, "w", **profile) as dst:
        dst.write(hill, 1)

    print("✅ Hillshade:", out_tif)
    return out_tif


def create_contours(elev_tif):
    out_tif = CONTOUR / "csidmapper_contours.tif"

    with rasterio.open(elev_tif) as src:
        elev = src.read(1, resampling=Resampling.bilinear).astype(np.float32)
        profile = src.profile.copy()
        transform = src.transform

    valid = elev[np.isfinite(elev)]
    if valid.size == 0:
        print("⚠️ Contour skipped, no valid elevation.")
        return None

    lo, hi = np.percentile(valid, [2, 98])
    terrain_range = hi - lo

    interval = 1 if terrain_range < 10 else 2 if terrain_range < 30 else 5 if terrain_range < 100 else 10
    levels = np.arange(np.floor(lo), np.ceil(hi) + interval, interval)

    h, w = elev.shape
    X, Y = np.meshgrid(np.arange(w), np.arange(h))

    fig, ax = plt.subplots()
    cs = ax.contour(X, Y, elev, levels=levels)
    plt.close(fig)

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    img = Image.fromarray(rgba, "RGBA")
    draw = ImageDraw.Draw(img)

    for segs in cs.allsegs:
        for seg in segs:
            if len(seg) < 2:
                continue
            pts = [(int(x), int(y)) for x, y in seg]
            draw.line(pts, fill=(255, 0, 0, 255), width=2)

    rgba = np.array(img)

    profile.update(dtype="uint8", count=4, nodata=None, compress="lzw")

    with rasterio.open(out_tif, "w", **profile) as dst:
        for i in range(4):
            dst.write(rgba[:, :, i], i + 1)

    print("✅ Contours:", out_tif)
    return out_tif


def export_one(tif, name):
    copy_geotiff(tif, name)
    save_png_jpg(tif, name)
    make_kmz(tif, name)


def main():
    print("\n🚀 CSIDMapper repair + full export started")

    ortho = latest_tif(["orthomosaic", "ortho"], ["dsm", "dem", "dtm", "hillshade", "contour", "ndvi", "gli"])
    dsm = latest_tif(["dsm"], ["hillshade", "contour"])
    dem = latest_tif(["dem"], ["hillshade", "contour"])
    dtm = latest_tif(["dtm"], ["hillshade", "contour"])

    print("ORTHO:", ortho)
    print("DSM:", dsm)
    print("DEM:", dem)
    print("DTM:", dtm)

    if ortho:
        ortho = repair_ortho_seams(ortho)
        export_one(ortho, "csidmapper_orthomosaic")

    if dsm:
        export_one(dsm, "csidmapper_dsm")

    if dem:
        export_one(dem, "csidmapper_dem")

    if dtm:
        export_one(dtm, "csidmapper_dtm")

    elev = dtm or dem or dsm

    if elev:
        hillshade = create_hillshade(elev)
        export_one(hillshade, "csidmapper_hillshade")

        contours = create_contours(elev)
        if contours:
            export_one(contours, "csidmapper_contours")
    else:
        print("⚠️ No DSM/DEM/DTM found, so hillshade and contours cannot be created.")

    print("\n✅ ALL EXPORTS COMPLETE")
    print("Check:")
    print(FINAL)


if __name__ == "__main__":
    main()
