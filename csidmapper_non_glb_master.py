#!/usr/bin/env python3
import os, json, shutil, subprocess, zipfile
from pathlib import Path

import cv2
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds
from plyfile import PlyData
from pyproj import CRS, Transformer
from scipy.ndimage import median_filter, distance_transform_edt
from PIL import Image

cv2.setNumThreads(0)
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

INPUT = Path("/home/sai/Desktop/1")
OUT = Path("/home/sai/Desktop/3")
WORK = OUT / "_FINAL_WORK"
RUN = OUT / "NON_GLB_MVP_RUN"
BEST = OUT / "BEST_OUTPUT"

for d in [WORK, RUN, BEST]:
    d.mkdir(parents=True, exist_ok=True)

ORTHO_TIF = RUN / "csidmapper_FINAL_orthomosaic_utm.tif"
ORTHO_JPG = RUN / "csidmapper_FINAL_orthomosaic_preview.jpg"
DSM_TIF = RUN / "csidmapper_FINAL_dsm_utm.tif"
DEM_TIF = RUN / "csidmapper_FINAL_dem_utm.tif"
DTM_TIF = RUN / "csidmapper_FINAL_dtm_utm.tif"
CLOUD_OUT = RUN / "csidmapper_FINAL_dense_cloud.ply"
REPORT = RUN / "csidmapper_processing_report.txt"

GSD = 0.06
MAX_SIZE = 12000
BLOCK = 256

def run(cmd):
    print("\n[RUN]", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True)

def exif_json(path):
    return json.loads(subprocess.check_output(["exiftool", "-json", "-n", str(path)], text=True))[0]

def pick(meta, keys, default=None):
    for k in keys:
        if k in meta:
            try:
                return float(meta[k])
            except Exception:
                pass
    return default

def qrot(q):
    qw, qx, qy, qz = q
    return np.array([
        [1 - 2*qy*qy - 2*qz*qz, 2*qx*qy - 2*qz*qw, 2*qx*qz + 2*qy*qw],
        [2*qx*qy + 2*qz*qw, 1 - 2*qx*qx - 2*qz*qz, 2*qy*qz - 2*qx*qw],
        [2*qx*qz - 2*qy*qw, 2*qy*qz + 2*qx*qw, 1 - 2*qx*qx - 2*qy*qy],
    ], dtype=np.float64)

def read_cameras(path):
    cams = {}
    with open(path) as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            p = line.split()
            cams[int(p[0])] = {
                "model": p[1],
                "w": int(p[2]),
                "h": int(p[3]),
                "params": list(map(float, p[4:])),
            }
    return cams

def read_images(path):
    imgs = {}
    with open(path) as f:
        lines = [l.strip() for l in f.readlines() if l.strip() and not l.startswith("#")]
    i = 0
    while i < len(lines):
        p = lines[i].split()
        q = np.array(list(map(float, p[1:5])), dtype=np.float64)
        t = np.array(list(map(float, p[5:8])), dtype=np.float64)
        R = qrot(q)
        C = -R.T @ t
        imgs[p[9]] = {"R": R, "t": t, "C": C, "camera_id": int(p[8])}
        i += 2
    return imgs

def project(X, Y, Z, im, cam):
    pts = np.stack([X, Y, Z], axis=0)
    cp = im["R"] @ pts + im["t"].reshape(3, 1)
    x = cp[0] / (cp[2] + 1e-9)
    y = cp[1] / (cp[2] + 1e-9)
    valid = cp[2] > 0.1

    p = cam["params"]
    model = cam["model"]

    if model == "SIMPLE_PINHOLE":
        f, cx, cy = p[:3]
        u, v = f*x + cx, f*y + cy
    elif model == "PINHOLE":
        fx, fy, cx, cy = p[:4]
        u, v = fx*x + cx, fy*y + cy
    elif model == "SIMPLE_RADIAL":
        f, cx, cy, k = p[:4]
        r2 = x*x + y*y
        d = 1 + k*r2
        u, v = f*x*d + cx, f*y*d + cy
    elif model == "RADIAL":
        f, cx, cy, k1, k2 = p[:5]
        r2 = x*x + y*y
        d = 1 + k1*r2 + k2*r2*r2
        u, v = f*x*d + cx, f*y*d + cy
    elif model == "OPENCV":
        fx, fy, cx, cy, k1, k2, p1, p2 = p[:8]
        r2 = x*x + y*y
        xd = x*(1+k1*r2+k2*r2*r2) + 2*p1*x*y + p2*(r2+2*x*x)
        yd = y*(1+k1*r2+k2*r2*r2) + p1*(r2+2*y*y) + 2*p2*x*y
        u, v = fx*xd + cx, fy*yd + cy
    else:
        f = p[0]
        u, v = f*x + cam["w"]/2, f*y + cam["h"]/2

    valid &= (u >= 2) & (u < cam["w"] - 3) & (v >= 2) & (v < cam["h"] - 3)
    return u.astype(np.float32), v.astype(np.float32), valid


def similarity_fit(src, dst):
    """
    Robust full 2D affine fit:
    COLMAP camera XY -> UTM Easting/Northing

    This fixes wrong KMZ placement caused by forcing similarity-only
    rotation/scale. Drone strip flights often need affine/reflection-safe fit.
    """
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)

    if len(src) < 3:
        raise ValueError("Need at least 3 GPS camera pairs for affine georeferencing")

    def fit_affine(s, d):
        A = np.column_stack([s[:, 0], s[:, 1], np.ones(len(s))])
        coef_x, *_ = np.linalg.lstsq(A, d[:, 0], rcond=None)
        coef_y, *_ = np.linalg.lstsq(A, d[:, 1], rcond=None)
        return np.array([
            [coef_x[0], coef_x[1], coef_x[2]],
            [coef_y[0], coef_y[1], coef_y[2]],
        ], dtype=np.float64)

    keep = np.ones(len(src), dtype=bool)

    for _ in range(4):
        M = fit_affine(src[keep], dst[keep])
        pred = np.column_stack([
            M[0,0]*src[:,0] + M[0,1]*src[:,1] + M[0,2],
            M[1,0]*src[:,0] + M[1,1]*src[:,1] + M[1,2],
        ])
        err = np.linalg.norm(pred - dst, axis=1)

        med = np.median(err[keep])
        mad = np.median(np.abs(err[keep] - med)) + 1e-6
        threshold = med + 3.5 * mad

        new_keep = err <= threshold

        if new_keep.sum() < 3:
            break

        if np.array_equal(new_keep, keep):
            break

        keep = new_keep

    M = fit_affine(src[keep], dst[keep])

    pred = np.column_stack([
        M[0,0]*src[:,0] + M[0,1]*src[:,1] + M[0,2],
        M[1,0]*src[:,0] + M[1,1]*src[:,1] + M[1,2],
    ])

    err = np.linalg.norm(pred - dst, axis=1)

    print("✅ GPS affine georeferencing")
    print(f"   Used pairs : {keep.sum()} / {len(src)}")
    print(f"   RMS error  : {np.sqrt(np.mean(err[keep]**2)):.2f} m")
    print(f"   Max error  : {np.max(err[keep]):.2f} m")

    return M


def inv_affine(M):
    return np.linalg.inv(np.vstack([M, [0, 0, 1]]))[:2]

def aff(M, x, y):
    return M[0, 0]*x + M[0, 1]*y + M[0, 2], M[1, 0]*x + M[1, 1]*y + M[1, 2]

def prepare_images():
    imgdir = WORK / "images"
    if imgdir.exists():
        shutil.rmtree(imgdir)
    imgdir.mkdir(parents=True)

    imgs = sorted([p for p in INPUT.iterdir() if p.suffix.lower() in [".jpg", ".jpeg", ".tif", ".tiff", ".png"]])
    if len(imgs) < 5:
        raise SystemExit("❌ Need at least 5 drone images inside /home/sai/Desktop/1")

    for p in imgs:
        shutil.copy2(p, imgdir / p.name)

    print(f"✅ Prepared {len(imgs)} images")
    return imgdir

def run_colmap(imgdir):
    db = WORK / "database.db"
    sparse = WORK / "sparse"
    dense = WORK / "dense"

    for p in [db, sparse, dense]:
        if p.exists():
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    sparse.mkdir(parents=True)

    run(["colmap", "feature_extractor",
         "--database_path", str(db),
         "--image_path", str(imgdir),
         "--ImageReader.single_camera", "1",
         "--ImageReader.camera_model", "OPENCV",
         "--FeatureExtraction.use_gpu", "0",
         "--SiftExtraction.max_image_size", "2200",
         "--SiftExtraction.max_num_features", "10000",
         "--SiftExtraction.peak_threshold", "0.008",
         "--SiftExtraction.edge_threshold", "12"])

    run(["colmap", "sequential_matcher",
         "--database_path", str(db),
         "--SequentialMatching.overlap", "12",
         "--FeatureMatching.use_gpu", "0",
         "--SiftMatching.max_ratio", "0.78"])

    run(["colmap", "mapper",
         "--database_path", str(db),
         "--image_path", str(imgdir),
         "--output_path", str(sparse),
         "--Mapper.filter_max_reproj_error", "3",
         "--Mapper.ba_refine_focal_length", "1",
         "--Mapper.ba_refine_principal_point", "1",
         "--Mapper.ba_refine_extra_params", "1"])

    model = sparse / "0"
    if not model.exists():
        raise SystemExit("❌ COLMAP sparse reconstruction failed")

    run(["colmap", "bundle_adjuster",
         "--input_path", str(model),
         "--output_path", str(model),
         "--BundleAdjustment.refine_focal_length", "1",
         "--BundleAdjustment.refine_principal_point", "1",
         "--BundleAdjustment.refine_extra_params", "1"])

    run(["colmap", "image_undistorter",
         "--image_path", str(imgdir),
         "--input_path", str(model),
         "--output_path", str(dense),
         "--output_type", "COLMAP",
         "--max_image_size", "2200"])

    fused = WORK / "dense_cloud.ply"
    try:
        run(["colmap", "patch_match_stereo",
             "--workspace_path", str(dense),
             "--workspace_format", "COLMAP",
             "--PatchMatchStereo.gpu_index", "-1",
             "--PatchMatchStereo.geom_consistency", "true",
             "--PatchMatchStereo.max_image_size", "1600",
             "--PatchMatchStereo.window_radius", "4",
             "--PatchMatchStereo.num_samples", "8",
             "--PatchMatchStereo.num_iterations", "3",
             "--PatchMatchStereo.cache_size", "2048"])

        run(["colmap", "stereo_fusion",
             "--workspace_path", str(dense),
             "--workspace_format", "COLMAP",
             "--input_type", "geometric",
             "--output_path", str(fused),
             "--StereoFusion.min_num_pixels", "5",
             "--StereoFusion.max_reproj_error", "1.8"])
    except subprocess.CalledProcessError:
        print("⚠️ Dense PatchMatch failed; exporting sparse reconstruction as point cloud fallback")
        run(["colmap", "model_converter",
             "--input_path", str(model),
             "--output_path", str(fused),
             "--output_type", "PLY"])

    shutil.copy2(fused, CLOUD_OUT)

    txt = WORK / "sparse_txt"
    if txt.exists():
        shutil.rmtree(txt)
    txt.mkdir()
    run(["colmap", "model_converter",
         "--input_path", str(model),
         "--output_path", str(txt),
         "--output_type", "TXT"])

    return fused, txt

def detect_epsg_and_fit(images, raw):
    gps = []
    for name in images:
        if name not in raw:
            continue
        m = exif_json(raw[name])
        lat = pick(m, ["GPSLatitude"])
        lon = pick(m, ["GPSLongitude"])
        if lat is not None and lon is not None:
            gps.append((lat, lon))

    if len(gps) < 3:
        raise SystemExit("❌ Not enough GPS-tagged images for UTM georeferencing")

    mean_lat = sum(a for a, b in gps) / len(gps)
    mean_lon = sum(b for a, b in gps) / len(gps)
    zone = int((mean_lon + 180) / 6) + 1
    epsg = 32600 + zone if mean_lat >= 0 else 32700 + zone

    to_utm = Transformer.from_crs("EPSG:4326", CRS.from_epsg(epsg), always_xy=True)

    src, dst = [], []
    for name, im in images.items():
        if name not in raw:
            continue
        m = exif_json(raw[name])
        lat = pick(m, ["GPSLatitude"])
        lon = pick(m, ["GPSLongitude"])
        if lat is None or lon is None:
            continue
        e, n = to_utm.transform(lon, lat)
        src.append([im["C"][0], im["C"][1]])
        dst.append([e, n])

    if len(src) < 3:
        raise SystemExit("❌ Not enough camera/GPS pairs")

    M = similarity_fit(src, dst)
    return epsg, M, inv_affine(M)

def make_rasters(fused, M, epsg):
    global GSD
    ply = PlyData.read(str(fused))
    v = ply["vertex"]

    X = np.asarray(v["x"], dtype=np.float64)
    Y = np.asarray(v["y"], dtype=np.float64)
    Z = np.asarray(v["z"], dtype=np.float64)

    ok = np.isfinite(X) & np.isfinite(Y) & np.isfinite(Z)
    X, Y, Z = X[ok], Y[ok], Z[ok]

    zlo, zhi = np.percentile(Z, [1, 99])
    ok = (Z >= zlo) & (Z <= zhi)
    X, Y, Z = X[ok], Y[ok], Z[ok]

    E, N = aff(M, X, Y)

    minE, maxE = np.percentile(E, [0.7, 99.3])
    minN, maxN = np.percentile(N, [0.7, 99.3])

    width = int((maxE - minE) / GSD) + 1
    height = int((maxN - minN) / GSD) + 1

    scale = max(width / MAX_SIZE, height / MAX_SIZE, 1.0)
    if scale > 1:
        GSD *= scale
        width = int((maxE - minE) / GSD) + 1
        height = int((maxN - minN) / GSD) + 1

    col = ((E - minE) / GSD).astype(np.int32)
    row = ((maxN - N) / GSD).astype(np.int32)
    inside = (row >= 0) & (row < height) & (col >= 0) & (col < width)

    buckets = {}
    for r, c, z in zip(row[inside], col[inside], Z[inside]):
        buckets.setdefault((int(r), int(c)), []).append(float(z))

    dsm = np.full((height, width), np.nan, dtype=np.float32)
    dem = np.full((height, width), np.nan, dtype=np.float32)

    for (r, c), zs in buckets.items():
        arr = np.asarray(zs, dtype=np.float32)
        dsm[r, c] = np.percentile(arr, 95)
        dem[r, c] = np.percentile(arr, 35)

    def fill(a):
        valid = np.isfinite(a)
        idx = distance_transform_edt(~valid, return_distances=False, return_indices=True)
        out = a[tuple(idx)]
        out = median_filter(out, 5).astype(np.float32)
        return out

    dsm = fill(dsm)
    dem = fill(dem)
    dtm = median_filter(dem, 15).astype(np.float32)

    transform = from_origin(minE, maxN, GSD, GSD)
    profile = dict(driver="GTiff", height=height, width=width, count=1, dtype="float32",
                   crs=f"EPSG:{epsg}", transform=transform, compress="lzw")

    for path, arr in [(DSM_TIF, dsm), (DEM_TIF, dem), (DTM_TIF, dtm)]:
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr, 1)
        print("✅ Saved:", path)

    return dem, minE, maxN, width, height

def render_ortho(images, cams, raw, Minv, dem, minE, maxN, width, height, epsg):
    items = []
    for name, im in images.items():
        if name not in raw:
            continue
        img = cv2.imread(str(raw[name]), cv2.IMREAD_COLOR)
        if img is None:
            continue
        sharp = cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
        items.append({"name": name, "im": im, "cam": cams[im["camera_id"]],
                      "img": cv2.cvtColor(img, cv2.COLOR_BGR2RGB), "sharp": sharp})

    if not items:
        raise SystemExit("❌ No image items to render")

    items = sorted(items, key=lambda x: x["sharp"], reverse=True)
    maxsharp = max(i["sharp"] for i in items)

    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    alpha = np.zeros((height, width), dtype=np.uint8)
    score_best = np.full((height, width), -1e18, dtype=np.float32)

    xbase = np.arange(width, dtype=np.float64)

    for idx, it in enumerate(items, 1):
        print(f"Orthorectifying {idx}/{len(items)} {it['name']}")
        im, cam, img = it["im"], it["cam"], it["img"]
        sharp_norm = max(0.2, it["sharp"] / maxsharp)

        for r0 in range(0, height, BLOCK):
            r1 = min(r0 + BLOCK, height)
            rr, cc = np.meshgrid(np.arange(r0, r1, dtype=np.float64), xbase, indexing="ij")

            E = minE + cc * GSD
            N = maxN - rr * GSD

            X = Minv[0, 0]*E + Minv[0, 1]*N + Minv[0, 2]
            Y = Minv[1, 0]*E + Minv[1, 1]*N + Minv[1, 2]
            Z = dem[r0:r1].astype(np.float64)

            u, v, valid = project(X.ravel(), Y.ravel(), Z.ravel(), im, cam)
            u = u.reshape(r1-r0, width)
            v = v.reshape(r1-r0, width)
            valid = valid.reshape(r1-r0, width)

            sampled = cv2.remap(img, u.astype(np.float32), v.astype(np.float32),
                                 interpolation=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))

            C = im["C"]
            dist = np.sqrt((X-C[0])**2 + (Y-C[1])**2 + (Z-C[2])**2)
            score = sharp_norm / (dist + 1e-6)

            border = np.minimum.reduce([u, v, cam["w"] - u, cam["h"] - v])
            score *= np.clip(border / 200.0, 0, 1)
            score[~valid] = -1e18

            current = score_best[r0:r1]
            replace = score > current

            if np.any(replace):
                rgb[r0:r1][replace] = sampled[replace]
                alpha[r0:r1][replace] = 255
                current[replace] = score[replace]
                score_best[r0:r1] = current

    valid = alpha > 0
    ys, xs = np.where(valid)
    if len(xs) == 0:
        raise SystemExit("❌ Orthomosaic rendering failed: zero valid pixels")

    pad = 20
    y1, y2 = max(ys.min()-pad, 0), min(ys.max()+pad, height)
    x1, x2 = max(xs.min()-pad, 0), min(xs.max()+pad, width)

    rgb = rgb[y1:y2, x1:x2]
    alpha = alpha[y1:y2, x1:x2]

    new_minE = minE + x1 * GSD
    new_maxN = maxN - y1 * GSD
    h2, w2 = alpha.shape
    transform = from_origin(new_minE, new_maxN, GSD, GSD)

    rgba = np.dstack([rgb, alpha])

    profile = dict(driver="GTiff", height=h2, width=w2, count=4, dtype="uint8",
                   crs=f"EPSG:{epsg}", transform=transform, compress="lzw", nodata=None)

    with rasterio.open(ORTHO_TIF, "w", **profile) as dst:
        for b in range(4):
            dst.write(rgba[:, :, b], b + 1)

    preview = rgb.copy()
    preview[alpha == 0] = 0
    cv2.imwrite(str(ORTHO_JPG), cv2.cvtColor(preview, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 98])

    print("✅ Saved:", ORTHO_TIF)
    print("✅ Saved:", ORTHO_JPG)

def copy_to_best():
    for p in RUN.glob("*"):
        if p.is_file() and p.suffix.lower() in [".tif", ".tiff", ".jpg", ".png", ".ply", ".txt"]:
            shutil.copy2(p, BEST / p.name)
            print("✅ BEST_OUTPUT:", BEST / p.name)

# ── FIXED: reads all 4 bands (RGBA), saves PNG not JPEG ──────────────────────
def make_orthomosaic_kmz():
    kmz   = BEST / "csidmapper_GOOGLE_EARTH.kmz"
    build = BEST / "KMZ_BUILD"
    files = build / "files"

    if build.exists():
        shutil.rmtree(build)
    files.mkdir(parents=True, exist_ok=True)

    with rasterio.open(ORTHO_TIF) as src:
        west, south, east, north = transform_bounds(
            src.crs, "EPSG:4326", *src.bounds, densify_pts=21
        )
        n_bands = src.count

        # Read RGBA if available, else RGB
        if n_bands >= 4:
            r = src.read(1)
            g = src.read(2)
            b = src.read(3)
            a = src.read(4).astype(np.uint8)
        else:
            r = src.read(1)
            g = src.read(2) if n_bands >= 2 else src.read(1)
            b = src.read(3) if n_bands >= 3 else src.read(1)
            a = None

    # Ensure uint8
    def to_u8(band):
        if band.dtype == np.uint8:
            return band
        band = band.astype(np.float32)
        valid = band[np.isfinite(band) & (band != 0)]
        if valid.size == 0:
            return np.zeros(band.shape, dtype=np.uint8)
        lo, hi = np.percentile(valid, [2, 98])
        if hi <= lo:
            hi = lo + 1
        out = np.clip((band - lo) * 255.0 / (hi - lo), 0, 255)
        out[~np.isfinite(out)] = 0
        return out.astype(np.uint8)

    r, g, b = to_u8(r), to_u8(g), to_u8(b)
    rgb = np.dstack([r, g, b])

    # Use existing alpha or derive from pixel values
    if a is None:
        a = np.where(rgb.mean(axis=2) > 2, 255, 0).astype(np.uint8)

    rgba = np.dstack([rgb, a])

    # Aspect-ratio-safe resize (never use thumbnail — it can silently distort)
    img = Image.fromarray(rgba, "RGBA")
    w0, h0 = img.size
    scale = min(4096 / w0, 4096 / h0, 1.0)
    new_w = max(1, round(w0 * scale))
    new_h = max(1, round(h0 * scale))
    img = img.resize((new_w, new_h), Image.LANCZOS)

    # Save as PNG to preserve alpha channel
    img_path = files / "orthomosaic.png"
    img.save(img_path, "PNG")

    kml = build / "doc.kml"
    kml.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
<name>CSIDMapper Orthomosaic</name>
<GroundOverlay>
<name>CSIDMapper Orthomosaic</name>
<drawOrder>50</drawOrder>
<Icon>
<href>files/orthomosaic.png</href>
<viewBoundScale>1</viewBoundScale>
</Icon>
<LatLonBox>
<north>{north:.10f}</north>
<south>{south:.10f}</south>
<east>{east:.10f}</east>
<west>{west:.10f}</west>
<rotation>0</rotation>
</LatLonBox>
</GroundOverlay>
</Document>
</kml>""", encoding="utf-8")

    with zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(kml, "doc.kml")
        z.write(img_path, "files/orthomosaic.png")

    print("✅ KMZ:", kmz)

def main():
    print("\n🚀 CSIDMapper MVP Non-GLB Master Pipeline")
    imgdir = prepare_images()
    fused, txt = run_colmap(imgdir)

    cams = read_cameras(txt / "cameras.txt")
    images = read_images(txt / "images.txt")
    raw = {p.name: p for p in INPUT.iterdir() if p.suffix.lower() in [".jpg", ".jpeg", ".tif", ".tiff", ".png"]}

    epsg, M, Minv = detect_epsg_and_fit(images, raw)
    print("✅ EPSG:", epsg)

    dem, minE, maxN, width, height = make_rasters(fused, M, epsg)
    render_ortho(images, cams, raw, Minv, dem, minE, maxN, width, height, epsg)

    with open(REPORT, "w") as f:
        f.write("CSIDMapper MVP Non-GLB Processing Report\n")
        f.write(f"Input: {INPUT}\n")
        f.write(f"Run output: {RUN}\n")
        f.write(f"Best output: {BEST}\n")
        f.write(f"EPSG: {epsg}\n")
        f.write(f"GSD: {GSD}\n")
        f.write("GLB: excluded\n")

    copy_to_best()
    make_orthomosaic_kmz()

    print("\n✅ MASTER NON-GLB PIPELINE COMPLETE")
    print("BEST_OUTPUT:", BEST)

if __name__ == "__main__":

    main()

    print("\n===================================")
    print("RUNNING POST PROCESSING")
    print("===================================\n")

    import subprocess

    post_steps = [

        "csidmapper_repair_export_all.py",
        "create_google_earth_kmz.py",
        "generate_pdf_report.py",
        "generate_combined_pdf_report.py",
        "csidmapper_finalize_outputs.py"

    ]

    for step in post_steps:

        print("\n-----------------------------------")
        print("RUNNING:", step)
        print("-----------------------------------\n")

        try:

            subprocess.run(
                ["python3", step],
                check=True
            )

            print("\n✅ DONE:", step)

        except Exception as e:

            print("\n❌ FAILED:", step)
            print(e)

    print("\n===================================")
    print("CSIDMapper FULL PIPELINE COMPLETE")
    print("===================================\n")

    print("CHECK:")
    print("/home/sai/Desktop/3/BEST_OUTPUT")
