CREATE TABLE IF NOT EXISTS roadguard_incidents (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS roadguard_incidents_created_at_idx
    ON roadguard_incidents (created_at DESC);

CREATE TABLE IF NOT EXISTS roadguard_rate_limits (
    bucket TEXT PRIMARY KEY,
    window_start BIGINT NOT NULL,
    hits INTEGER NOT NULL CHECK (hits >= 0)
);
