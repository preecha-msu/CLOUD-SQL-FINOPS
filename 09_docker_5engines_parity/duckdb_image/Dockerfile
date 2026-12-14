FROM python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
RUN pip install --upgrade pip && \
    (pip install duckdb==2.0.0 pyarrow==18.1.0 psutil==6.1.1 numpy==2.2.1 || \
     pip install duckdb pyarrow psutil numpy) && \
    pip freeze > /etc/duckdb_pip_freeze.lock
WORKDIR /var/lib/duckdb
CMD ["sleep", "infinity"]
