#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

INPUT_DIR="${1:-/home/sai/Desktop/1}"
OUTPUT_DIR="${2:-/home/sai/Desktop/2}"

unset PROJ_LIB
unset PROJ_DATA
unset GDAL_DATA
unset PYTHONPATH
unset PROJ_NETWORK

export PROJ_LIB=/usr/share/proj
export PROJ_DATA=/usr/share/proj
export GDAL_DATA=/usr/share/gdal

if [ -x "../venv/bin/python" ]; then
  PYTHON="../venv/bin/python"
elif [ -x "venv/bin/python" ]; then
  PYTHON="venv/bin/python"
else
  PYTHON="python3"
fi

echo "STARTING CSIDMAPPER"
echo "Input : ${INPUT_DIR}"
echo "Output: ${OUTPUT_DIR}"

"${PYTHON}" csidmapper_wrapper.py "${INPUT_DIR}" "${OUTPUT_DIR}"

echo
echo "DONE"
echo "Best outputs: ${OUTPUT_DIR}/BEST_OUTPUT"
