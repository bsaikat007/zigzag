CSIDMapper MVP Non-GLB Fresh Folder

Put this fresh folder here:
  /home/sai/Desktop/csidmapper_mvp_non_glb

Input drone images:
  /home/sai/Desktop/1

Output:
  /home/sai/Desktop/2

Best output:
  /home/sai/Desktop/2/BEST_OUTPUT

First-time install:
  chmod +x install.sh
  ./install.sh

Main run:
  source venv/bin/activate
  python3 csidmapper_non_glb_master.py

Optional after master:
  python3 save_best_output.py
  python3 create_google_earth_kmz.py
  python3 run_contour_pipeline.py
  python3 run_hillshade_pipeline.py
  python3 export_all_formats.py

Do not use GLB / GLTF / Delaunay / Poisson scripts for this MVP.
