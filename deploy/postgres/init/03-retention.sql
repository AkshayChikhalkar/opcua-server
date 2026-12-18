-- Compress samples older than 7 days. Drop samples older than 180 days.
-- These policies only apply after the samples hypertable exists (02-schema.sql).

ALTER TABLE samples SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'signal_id'
);

SELECT add_compression_policy('samples', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_retention_policy('samples', INTERVAL '180 days', if_not_exists => TRUE);
