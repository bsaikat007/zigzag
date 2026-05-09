#!/usr/bin/env bash
set -e

sudo apt update
sudo apt install -y colmap gdal-bin exiftool python3-venv python3-pip

python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "✅ CSIDMapper MVP non-GLB environment ready"
