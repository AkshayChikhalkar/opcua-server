-- Tag every controller with the vehicle that produced it (for merged fleet DBs).
ALTER TABLE controllers
    ADD COLUMN IF NOT EXISTS vehicle text NOT NULL DEFAULT 'unknown';

CREATE INDEX IF NOT EXISTS controllers_vehicle_idx ON controllers (vehicle);
