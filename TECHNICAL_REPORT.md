# CSIDMapper MVP Technical Report

Date: 2026-06-16

## 1. Objective

The objective was to process drone images from:

```text
/home/sai/Desktop/1
```

and generate GIS/photogrammetry outputs in:

```text
/home/sai/Desktop/2
```

The cleaned processing folder is:

```text
/home/sai/Desktop/csidmapper_mvp
```

## 2. Main Codes Used

Only the following codes are required for the processing workflow that was run:

| File | Purpose |
|---|---|
| `run_process.sh` | Simple one-command runner. Uses default input `/home/sai/Desktop/1` and output `/home/sai/Desktop/2`. |
| `csidmapper_wrapper.py` | Wrapper that accepts input and output folders, then calls the main pipeline. |
| `csidmapper_non_glb_master.py` | Main photogrammetry pipeline. Runs COLMAP, georeferencing, raster generation, orthomosaic generation, and KMZ export. |
| `requirements.txt` | Python package requirements. |
| `install.sh` | Original installation helper. |

The current easy run command is:

```bash
cd /home/sai/Desktop/csidmapper_mvp
./run_process.sh
```

Custom input/output can also be used:

```bash
./run_process.sh /path/to/input_images /path/to/output_folder
```

## 3. Processing Pipeline

The pipeline performs these main steps:

1. Copies input drone images into a working folder.
2. Runs COLMAP feature extraction.
3. Runs COLMAP sequential feature matching.
4. Runs COLMAP sparse reconstruction / mapping.
5. Runs COLMAP bundle adjustment.
6. Runs COLMAP image undistortion.
7. Attempts COLMAP dense PatchMatch stereo.
8. If dense PatchMatch fails because CUDA is unavailable, exports the sparse reconstruction as a PLY point cloud fallback.
9. Reads image GPS EXIF metadata using `exiftool`.
10. Fits GPS-based affine georeferencing into UTM coordinates.
11. Generates DSM, DEM, and DTM GeoTIFF rasters.
12. Generates a georeferenced orthomosaic GeoTIFF.
13. Generates an orthomosaic preview JPG.
14. Generates a Google Earth KMZ.
15. Writes a processing report.

## 4. Expected Outputs

The best output folder is:

```text
/home/sai/Desktop/2/BEST_OUTPUT
```

Expected output files:

| File | Description |
|---|---|
| `csidmapper_FINAL_orthomosaic_utm.tif` | Georeferenced orthomosaic GeoTIFF. |
| `csidmapper_FINAL_orthomosaic_preview.jpg` | Visual preview of the orthomosaic. |
| `csidmapper_FINAL_dsm_utm.tif` | Digital Surface Model. |
| `csidmapper_FINAL_dem_utm.tif` | Digital Elevation Model. |
| `csidmapper_FINAL_dtm_utm.tif` | Digital Terrain Model. |
| `csidmapper_FINAL_dense_cloud.ply` | Point cloud output. Dense if CUDA PatchMatch works; sparse fallback if CUDA fails. |
| `csidmapper_GOOGLE_EARTH.kmz` | Google Earth overlay. |
| `csidmapper_processing_report.txt` | Processing summary. |

## 5. CUDA/GPU Issue Diagnosis

### 5.1 What happened

COLMAP was installed with CUDA support:

```text
COLMAP 3.13.0.dev0
Commit c5f9cefc on 2025-10-23 with CUDA
```

However, when COLMAP tried to use CUDA, it failed with:

```text
CUDA error ... no CUDA-capable device is detected
```

`nvidia-smi` also failed:

```text
NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver.
Make sure that the latest NVIDIA driver is installed and running.
```

### 5.2 Hardware is present

The system does have an NVIDIA GPU on PCI:

```text
01:00.0 VGA compatible controller: NVIDIA Corporation Device 25ad
01:00.1 Audio device: NVIDIA Corporation Device 2291
```

It also has Intel integrated graphics:

```text
00:02.0 VGA compatible controller: Intel Corporation Alder Lake-P GT1 [UHD Graphics]
```

### 5.3 What is missing or broken

The problem is not that the code lacks CUDA support. The problem is that the operating system cannot expose the NVIDIA GPU correctly to CUDA programs.

Evidence:

1. `nvidia-smi` cannot communicate with the NVIDIA driver.
2. `/dev/nvidia*` device files are missing:

```text
ls: cannot access '/dev/nvidia*': No such file or directory
```

3. Kernel modules are loaded:

```text
nvidia
nvidia_modeset
nvidia_drm
nvidia_uvm
```

but the NVIDIA device nodes are not available, so user-space CUDA tools cannot access the GPU.

This usually means one or more of the following:

| Possible Cause | Explanation |
|---|---|
| NVIDIA driver installation is incomplete or mismatched | Kernel modules exist, but user-space driver access is broken. |
| Driver version does not match the running kernel | The driver may have been built for another kernel version or not fully installed after an update. |
| Secure Boot is blocking NVIDIA kernel module operation | Common on Ubuntu laptops if Secure Boot is enabled and NVIDIA modules are unsigned. |
| NVIDIA device nodes were not created | `/dev/nvidia0`, `/dev/nvidiactl`, and related files are missing. |
| Hybrid graphics configuration issue | Laptop may be using Intel iGPU while NVIDIA dGPU is not correctly activated. |
| Reboot required after driver install/update | NVIDIA drivers often need reboot after installation or DKMS rebuild. |

### 5.4 Recommended driver

Ubuntu driver detection reports the recommended NVIDIA driver as:

```text
nvidia-driver-580-open - third-party non-free recommended
```

Other available drivers include `nvidia-driver-535`, `nvidia-driver-580`, and `nvidia-driver-595` variants.

## 6. Why the Pipeline Worked on CPU

The code was modified to avoid GPU usage for COLMAP SIFT:

```text
--FeatureExtraction.use_gpu 0
--FeatureMatching.use_gpu 0
```

This allowed feature extraction and matching to run on CPU.

Dense PatchMatch still attempted CUDA and failed because this COLMAP build does not provide a fully working CPU PatchMatch path in the current environment. To keep the pipeline working, the code now falls back to:

```text
colmap model_converter --output_type PLY
```

This exports the sparse COLMAP reconstruction as the point cloud. That is why the workflow completed even though CUDA dense stereo failed.

## 7. Important Quality Note

Because CUDA dense PatchMatch failed, the PLY point cloud is a sparse fallback, not a true dense stereo cloud.

The orthomosaic, DSM, DEM, and DTM can still be generated, but terrain surface quality will be lower than a full dense reconstruction. For best 3D/terrain quality, the NVIDIA CUDA issue should be fixed and the process rerun.

## 8. How to Fix CUDA Before Rerunning

Suggested checks:

```bash
nvidia-smi
ls -la /dev/nvidia*
ubuntu-drivers devices
```

If `nvidia-smi` still fails, reinstall or switch NVIDIA driver. On this system, Ubuntu recommends:

```bash
sudo apt install nvidia-driver-580-open
sudo reboot
```

After reboot, verify:

```bash
nvidia-smi
ls -la /dev/nvidia*
```

Expected healthy result:

1. `nvidia-smi` shows the NVIDIA GPU name, driver version, CUDA version, and GPU memory.
2. `/dev/nvidia0`, `/dev/nvidiactl`, and related device nodes exist.
3. COLMAP no longer reports `no CUDA-capable device is detected`.

If Secure Boot is enabled, the NVIDIA module may still be blocked. In that case, either enroll the driver signing key during installation or disable Secure Boot in BIOS/UEFI.

## 9. Summary

The processing code is working. The CUDA issue is an environment/driver problem, not a Python pipeline problem.

The system has NVIDIA hardware, and COLMAP is compiled with CUDA, but CUDA cannot run because the NVIDIA driver is not correctly accessible to user-space programs. Therefore, the pipeline was forced to use CPU for feature extraction and matching, and it used a sparse point cloud fallback when dense CUDA PatchMatch failed.
