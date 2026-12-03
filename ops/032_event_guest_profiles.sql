-- Event-local profiles. Only surviving legacy values can be snapshotted;
-- previously overwritten historical event profiles cannot be reconstructed.
-- NULL identifies newly added columns only. Each column becomes NOT NULL with
-- an empty default, so repeating this script never copies global values again.
ALTER TABLE px_event_guests ADD COLUMN IF NOT EXISTS name VARCHAR(160);
UPDATE px_event_guests eg SET name = COALESCE(g.name, '') FROM px_guests g WHERE g.id = eg.guest_id AND eg.name IS NULL;
ALTER TABLE px_event_guests ALTER COLUMN name SET DEFAULT '';
ALTER TABLE px_event_guests ALTER COLUMN name SET NOT NULL;
ALTER TABLE px_event_guests ADD COLUMN IF NOT EXISTS job_title VARCHAR(160);
UPDATE px_event_guests eg SET job_title = COALESCE(g.job_title, '') FROM px_guests g WHERE g.id = eg.guest_id AND eg.job_title IS NULL;
ALTER TABLE px_event_guests ALTER COLUMN job_title SET DEFAULT '';
ALTER TABLE px_event_guests ALTER COLUMN job_title SET NOT NULL;
ALTER TABLE px_event_guests ADD COLUMN IF NOT EXISTS organization VARCHAR(200);
UPDATE px_event_guests eg SET organization = COALESCE(g.organization, '') FROM px_guests g WHERE g.id = eg.guest_id AND eg.organization IS NULL;
ALTER TABLE px_event_guests ALTER COLUMN organization SET DEFAULT '';
ALTER TABLE px_event_guests ALTER COLUMN organization SET NOT NULL;
