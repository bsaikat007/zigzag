#!/usr/bin/env python3
from pathlib import Path
import shutil

ROOT = Path("/home/sai/Desktop/3")
BEST = ROOT / "BEST_OUTPUT"
FINAL = BEST / "FINAL_ALL_EXPORTS"
POINTCLOUD = FINAL / "POINT_CLOUD"

BEST.mkdir(parents=True, exist_ok=True)
FINAL.mkdir(parents=True, exist_ok=True)
POINTCLOUD.mkdir(parents=True, exist_ok=True)

SEARCH_DIRS = [
    ROOT,
    ROOT / "NON_GLB_MVP_RUN",
    ROOT / "_FINAL_WORK",
    ROOT / "_FINAL_WORK/dense",
    ROOT / "_FINAL_WORK/dense_sharp",
    ROOT / "_FINAL_WORK/dense_lowmem",
]

EXTENSIONS = [
    ".tif", ".tiff",
    ".jpg", ".jpeg",
    ".png",
    ".kmz",
    ".pdf",
    ".txt",
    ".geojson",
    ".gpkg",
    ".shp",
    ".ply",
    ".las",
    ".laz",
]

PLY_PRIORITY_NAMES = [
    "csidmapper_FINAL_dense_cloud.ply",
    "csidmapper_dense_point_cloud.ply",
    "dense_cloud.ply",
    "fused.ply",
    "fused_lowmem.ply",
    "fused_sharp.ply",
]

latest = {}

print("\n===================================")
print("CSIDMAPPER FINAL OUTPUT COLLECTOR")
print("===================================\n")

for folder in SEARCH_DIRS:
    if not folder.exists():
        continue

    for f in folder.rglob("*"):
        if not f.is_file():
            continue

        if "BEST_OUTPUT" in str(f):
            continue

        if f.suffix.lower() not in EXTENSIONS:
            continue

        key = f.name.lower()

        if key not in latest or f.stat().st_mtime > latest[key].stat().st_mtime:
            latest[key] = f

# force important point clouds
for folder in SEARCH_DIRS:
    if not folder.exists():
        continue

    for name in PLY_PRIORITY_NAMES:
        p = folder / name
        if p.exists():
            latest[p.name.lower()] = p

copied = 0
ply_count = 0

for name, src in latest.items():
    if src.suffix.lower() in [".ply", ".las", ".laz"]:
        dst = POINTCLOUD / src.name
        ply_count += 1
    else:
        dst = BEST / src.name

    try:
        shutil.copy2(src, dst)
        copied += 1
        print("✅ Copied:", dst)
    except Exception as e:
        print("❌ Failed:", src)
        print(e)

manifest = BEST / "CSIDMapper_Final_Output_Manifest.txt"

with open(manifest, "w") as f:
    f.write("CSIDMapper Final Output Manifest\n")
    f.write("================================\n\n")
    f.write(f"BEST_OUTPUT: {BEST}\n")
    f.write(f"FINAL_ALL_EXPORTS: {FINAL}\n")
    f.write(f"POINT_CLOUD: {POINTCLOUD}\n\n")

    f.write("Files:\n")
    for p in sorted(BEST.rglob("*")):
        if p.is_file():
            size_mb = round(p.stat().st_size / (1024 * 1024), 2)
            f.write(f"- {p}  ({size_mb} MB)\n")

print("\n===================================")
print("FINAL OUTPUT READY")
print("===================================")
print("BEST_OUTPUT:", BEST)
print("POINT CLOUD FOLDER:", POINTCLOUD)
print("Total copied:", copied)
print("Point cloud files:", ply_count)

if ply_count == 0:
    print("\n⚠️ No .PLY found. This means dense cloud was not generated or COLMAP stereo_fusion failed.")
else:
    print("\n✅ .PLY point cloud is now included in final outputs.")
