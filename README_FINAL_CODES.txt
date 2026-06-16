CSIDMapper Final Codes

These are the files needed for the processing run used today.

Used in the process:
1. csidmapper_wrapper.py
   - Entry point for easy input/output folder selection.
   - Command format:
     python csidmapper_wrapper.py <input_folder> <output_folder>

2. csidmapper_non_glb_master.py
   - Main processing pipeline.
   - Runs COLMAP feature extraction, matching, mapping, undistortion.
   - Exports rasters, orthomosaic preview, point cloud, report, and KMZ.
   - Uses CPU for SIFT because this machine has no CUDA-capable GPU.
   - Falls back to sparse PLY if dense PatchMatch cannot run without CUDA.

3. requirements.txt
   - Python package list.

4. install.sh
   - Original install helper.

5. run_process.sh
   - Simple runner added for this cleaned folder.

Default run:
  cd "/home/sai/Desktop/csidmapper_mvp/final codes"
  ./run_process.sh

Run with custom folders:
  ./run_process.sh /home/sai/Desktop/1 /home/sai/Desktop/2

Default input:
  /home/sai/Desktop/1

Default output:
  /home/sai/Desktop/2

Best output folder:
  /home/sai/Desktop/2/BEST_OUTPUT

Not used in today's wrapper run:
  create_google_earth_kmz.py
  create_topdown_view.py
  csidmapper_3d_exports.py
  csidmapper_finalize_outputs.py
  csidmapper_repair_export_all.py
  generate_pdf_report.py
  generate_combined_pdf_report.py
  orient_pointcloud_northup.py
  OLD_BACKUPS_UNUSED/
  backup files
