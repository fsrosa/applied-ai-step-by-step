#!/bin/sh
# Print fresh values for every infra secret, to paste into .env (required before INFRA_ENV=vps).
# Writes nothing. Langfuse keys and the Langfuse DB/ClickHouse/MinIO passwords only take effect on an
# empty infra/data (first start or `make infra-reset`).
set -eu

hex() { openssl rand -hex "$1"; }

cat <<EOF
LITELLM_MASTER_KEY=sk-$(hex 24)
LITELLM_CACHE_REDIS_PASSWORD=$(hex 24)
LANGFUSE_PUBLIC_KEY=pk-lf-$(hex 16)
LANGFUSE_SECRET_KEY=sk-lf-$(hex 24)
LANGFUSE_NEXTAUTH_SECRET=$(openssl rand -base64 32)
LANGFUSE_SALT=$(hex 24)
LANGFUSE_ENCRYPTION_KEY=$(hex 32)
LANGFUSE_DB_PASSWORD=$(hex 24)
LANGFUSE_CLICKHOUSE_PASSWORD=$(hex 24)
LANGFUSE_REDIS_PASSWORD=$(hex 24)
LANGFUSE_MINIO_PASSWORD=$(hex 24)
LANGFUSE_INIT_USER_PASSWORD=$(hex 16)
LAB_POSTGRES_PASSWORD=$(hex 24)
# Also update PGVECTOR_URL with the new LAB_POSTGRES_PASSWORD.
EOF
