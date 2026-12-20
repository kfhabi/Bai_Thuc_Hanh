CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY,
    device_id TEXT NOT NULL,
    ts INTEGER NOT NULL CHECK (ts >= 0),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    uptime INTEGER NOT NULL CHECK (uptime >= 0),
    boot_id TEXT,
    temp REAL,
    hum REAL,
    temp_unit TEXT NOT NULL CHECK (temp_unit = 'C'),
    hum_unit TEXT NOT NULL CHECK (hum_unit = '%'),
    temp_valid INTEGER NOT NULL CHECK (temp_valid IN (0, 1)),
    hum_valid INTEGER NOT NULL CHECK (hum_valid IN (0, 1)),
    rain INTEGER,
    rain_unit TEXT CHECK (rain_unit = 'binary'),
    rain_valid INTEGER CHECK (rain_valid IN (0, 1) AND (rain IS NOT NULL OR rain_valid = 0)),
    quality_reason TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    CHECK (temp IS NOT NULL OR temp_valid = 0),
    CHECK (hum IS NOT NULL OR hum_valid = 0)
);

CREATE INDEX IF NOT EXISTS idx_telemetry_device_ts ON telemetry (device_id, ts);
CREATE INDEX IF NOT EXISTS idx_telemetry_dedup_window ON telemetry (device_id, payload_hash, ts);
CREATE UNIQUE INDEX IF NOT EXISTS idx_telemetry_boot_seq
    ON telemetry (device_id, boot_id, seq) WHERE boot_id IS NOT NULL;
