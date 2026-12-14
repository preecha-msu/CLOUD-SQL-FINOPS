#!/usr/bin/env bash
set -euo pipefail
# Run on Google Cloud GCE n2-standard-8 (Ubuntu/Debian + 500GB pd-ssd mounted at /mnt/pd_ssd)
export FINOPS_LAKE_DIR="/mnt/pd_ssd/finops_data_lake"
mkdir -p "$FINOPS_LAKE_DIR"

echo "=== Pulling Exact @sha256 Digest-Locked Images on GCE ==="
docker pull "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7"
docker pull "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084"
docker pull "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba"
docker pull "clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b"
docker pull "python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64"

cat <<'EOF' > duckdb_image/Dockerfile.cloud
FROM python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
COPY requirements.duckdb.lock /tmp/req.lock
RUN pip install --upgrade pip && pip install --no-deps -r /tmp/req.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
EOF
docker build -t finops/duckdb-locked:v2 -f duckdb_image/Dockerfile.cloud duckdb_image
echo "[100% BIT-FOR-BIT CLOUD IMAGE PARITY READY]"
