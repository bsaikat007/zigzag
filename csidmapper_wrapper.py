#!/usr/bin/env python3
"""
Wrapper script for CSIDMapper pipeline that accepts input/output folder arguments.
This allows the Tauri desktop app to run the pipeline with dynamic paths.
"""
import sys
import os
from pathlib import Path

# Parse command line arguments
if len(sys.argv) < 3:
    print("Usage: python csidmapper_wrapper.py <input_folder> <output_folder>")
    sys.exit(1)

input_folder = Path(sys.argv[1]).resolve()
output_folder = Path(sys.argv[2]).resolve()

if not input_folder.exists():
    print(f"Error: Input folder does not exist: {input_folder}")
    sys.exit(1)

# Monkey-patch the hardcoded paths in the master pipeline
import csidmapper_non_glb_master

# Override the hardcoded paths before main() runs
csidmapper_non_glb_master.INPUT = input_folder
csidmapper_non_glb_master.OUT = output_folder
csidmapper_non_glb_master.WORK = output_folder / "_FINAL_WORK"
csidmapper_non_glb_master.RUN = output_folder / "NON_GLB_MVP_RUN"
csidmapper_non_glb_master.BEST = output_folder / "BEST_OUTPUT"

# Create directories
for d in [csidmapper_non_glb_master.WORK, csidmapper_non_glb_master.RUN, csidmapper_non_glb_master.BEST]:
    d.mkdir(parents=True, exist_ok=True)

# Update output file paths
csidmapper_non_glb_master.ORTHO_TIF = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_orthomosaic_utm.tif"
csidmapper_non_glb_master.ORTHO_JPG = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_orthomosaic_preview.jpg"
csidmapper_non_glb_master.DSM_TIF = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_dsm_utm.tif"
csidmapper_non_glb_master.DEM_TIF = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_dem_utm.tif"
csidmapper_non_glb_master.DTM_TIF = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_dtm_utm.tif"
csidmapper_non_glb_master.CLOUD_OUT = csidmapper_non_glb_master.RUN / "csidmapper_FINAL_dense_cloud.ply"
csidmapper_non_glb_master.REPORT = csidmapper_non_glb_master.RUN / "csidmapper_processing_report.txt"

print(f"\n🚀 CSIDMapper Pipeline Wrapper")
print(f"Input: {input_folder}")
print(f"Output: {output_folder}")
print(f"Starting pipeline...\n")

# Run the main pipeline
csidmapper_non_glb_master.main()
