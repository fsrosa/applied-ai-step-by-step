#!/bin/sh
# Print fresh values for every infra secret, to paste into .env (required before INFRA_ENV=vps).
# Writes nothing. Langfuse keys and the Langfuse DB/ClickHouse/MinIO passwords only take effect on an
# empty infra/data (first start or `make infra-reset`).
set -eu

hex() { openssl rand -hex "$1"; }

# Lesson-8 canary: four random words and four digits, e.g. amber-otter-violet-quill-4821.
WORDS="amber anchor aspen basil birch cedar cobalt comet coral crane delta ember fable fern flint garnet
harbor hazel indigo iris jasper juniper kelp lantern lark linen maple marble meadow nectar onyx opal
orchid otter pebble pine quartz quill raven reed river saffron sage slate sparrow spruce thistle tide
topaz tulip umber velvet violet walnut willow wren yarrow zephyr cinder dune glacier"
word() { n=$(echo "$WORDS" | wc -w); i=$(( $(od -An -N2 -tu2 /dev/urandom | tr -d ' ') % n + 1 )); echo "$WORDS" | tr -s ' \n' '\n\n' | sed -n "${i}p"; }
canary() { echo "$(word)-$(word)-$(word)-$(word)-$(( $(od -An -N2 -tu2 /dev/urandom | tr -d ' ') % 9000 + 1000 ))"; }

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
L8_CANARY=$(canary)
# Also update PGVECTOR_URL with the new LAB_POSTGRES_PASSWORD.
EOF
