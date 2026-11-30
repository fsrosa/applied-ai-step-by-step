-- Runs once, on an empty data dir (first start or after `make infra-reset`).
-- Lesson schemas are owned by the lab's migrations, not by infra.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
