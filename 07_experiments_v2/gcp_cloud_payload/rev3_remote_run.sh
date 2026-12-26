#!/usr/bin/env bash
set -euo pipefail
ROLE="$1"
TAG="$2"
SSD_GIB="$3"
cd "$HOME/payload"
sudo python3 -u rev3_cloud_worker.py --role "$ROLE" --env-tag "$TAG" --ssd-gib "$SSD_GIB" --pd-mount /mnt/pd_ssd --nvme-mount /mnt/local_nvme --out-dir /mnt/pd_ssd/rev3_results 2>&1 | tee "/mnt/pd_ssd/rev3_worker_${TAG}.log"
